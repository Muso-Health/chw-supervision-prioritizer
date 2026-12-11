from typing import Any

import pytest

from prioritizer.domain.config import (
    ComponentSpec,
    FeedbackParams,
    IdentityParams,
    Normalization,
    PredictorModel,
    PrioritizerConfig,
    ReaccreditationParams,
)
from prioritizer.domain.errors import InvalidConfig


def component(**overrides: Any) -> dict[str, Any]:
    base = {
        "slot": "i1",
        "indicator_id": "chw-household-coverage",
        "criterion": "coverage",
        "weight": 1,
        "normalization": "percentile",
    }
    return base | overrides


def config(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"config_version": "1", "components": [component()]}
    return base | overrides


def errors_of(data: dict[str, Any]) -> tuple[str, ...]:
    with pytest.raises(InvalidConfig) as caught:
        PrioritizerConfig.from_mapping(data)
    return caught.value.errors


def test_defaults_peer_pool_level_and_naive_predictor() -> None:
    parsed = PrioritizerConfig.from_mapping(config())

    assert parsed.config_version == "1"
    assert parsed.peer_pool_level == "c10_site_uuid"
    assert parsed.predictor.model is PredictorModel.NAIVE
    assert parsed.predictor.params == {}
    assert parsed.components == (
        ComponentSpec(
            slot="i1",
            indicator_id="chw-household-coverage",
            criterion="coverage",
            weight=1.0,
            normalization=Normalization.PERCENTILE,
            params={},
        ),
    )


def test_reads_predictor_params_and_component_params() -> None:
    parsed = PrioritizerConfig.from_mapping(
        config(
            peer_pool_level="c20_health_area_uuid",
            predictor={"model": "holt", "params": {"alpha": 0.5, "beta": 0.2}},
            components=[component(normalization="direct", params={"direction": "lower_is_need"})],
        )
    )

    assert parsed.peer_pool_level == "c20_health_area_uuid"
    assert parsed.predictor.model is PredictorModel.HOLT
    assert parsed.predictor.params == {"alpha": 0.5, "beta": 0.2}
    assert parsed.components[0].normalization is Normalization.DIRECT
    assert parsed.components[0].params == {"direction": "lower_is_need"}


def test_criteria_in_config_order() -> None:
    parsed = PrioritizerConfig.from_mapping(
        config(components=[component(), component(slot="i2", criterion="timeliness")])
    )

    assert parsed.criteria == ("coverage", "timeliness")


@pytest.mark.parametrize(
    ("data", "fragment"),
    [
        ({"components": [component()]}, "config_version"),
        (config(components=[]), "components"),
        (config(peer_pool_level="c40_chw_id"), "peer_pool_level"),
        (config(predictor={"model": "arima"}), "predictor.model"),
        (config(predictor={"model": "ewma", "params": {"lambda": 1.5}}), "lambda"),
        (config(predictor={"model": "holt", "params": {"alpha": 0}}), "alpha"),
        (config(components=[component(slot="i17")]), "slot"),
        (config(components=[component(weight=-0.1)]), "weight"),
        (config(components=[component(weight=1.5)]), "weight"),
        (config(components=[component(weight="x")]), "weight"),
        (config(components=[component(normalization="zscore")]), "normalization"),
        (config(components=[component(indicator_id="")]), "indicator_id"),
        (config(components=[component(), component(slot="i2")]), "duplicate criterion"),
        (config(components=[component(params={"direction": "up"})]), "direction"),
        (
            config(components=[component(), component(criterion="timeliness")]),
            "duplicate slot 'i1'",
        ),
        (config(components=["nope"]), "components[0]"),
    ],
)
def test_rejects_invalid_config_naming_the_field(data: dict[str, Any], fragment: str) -> None:
    errors = errors_of(data)

    assert any(fragment in e for e in errors), errors


def test_rejects_a_non_mapping() -> None:
    with pytest.raises(InvalidConfig):
        PrioritizerConfig.from_mapping([])  # type: ignore[arg-type]


REACCREDITATION = {
    "transform": "reaccreditation",
    "months_since_slot": "i6",
    "pass_threshold": 14,
    "min_score": 0,
    "max_score": 20,
}


def test_reaccreditation_params_default_half_life_and_gap() -> None:
    parsed = PrioritizerConfig.from_mapping(
        config(components=[component(slot="i5", params=REACCREDITATION)])
    )

    transform = parsed.components[0].transform
    assert isinstance(transform, ReaccreditationParams)
    assert transform.half_life_months == 3.0
    assert transform.gap == (0.4, 0.6)
    assert transform.months_since_slot == "i6"


def test_feedback_params_default_alpha_four_and_pool_prior() -> None:
    parsed = PrioritizerConfig.from_mapping(
        config(components=[component(params={"transform": "feedback", "confidence_slot": "i9"})])
    )

    assert parsed.components[0].transform == FeedbackParams(confidence_slot="i9")
    assert FeedbackParams(confidence_slot="i9").alpha == 4.0
    assert FeedbackParams(confidence_slot="i9").prior is None


def test_components_without_transform_are_identity() -> None:
    parsed = PrioritizerConfig.from_mapping(config())

    assert parsed.components[0].transform == IdentityParams()


@pytest.mark.parametrize(
    ("params", "fragment"),
    [
        ({"transform": "magic"}, "transform"),
        (REACCREDITATION | {"months_since_slot": "x"}, "months_since_slot"),
        (REACCREDITATION | {"pass_threshold": 120}, "pass_threshold"),
        (REACCREDITATION | {"half_life_months": 0}, "half_life_months"),
        (REACCREDITATION | {"gap": [0.7, 0.3]}, "gap"),
        (REACCREDITATION | {"gap": [0.4]}, "gap"),
        ({"transform": "objective"}, "max_score"),
        ({"transform": "objective", "max_score": -1}, "max_score"),
        ({"transform": "feedback"}, "confidence_slot"),
        ({"transform": "feedback", "confidence_slot": "i9", "alpha": 0}, "alpha"),
        ({"transform": "feedback", "confidence_slot": "i9", "prior": 2}, "prior"),
    ],
)
def test_rejects_invalid_transform_params(params: dict[str, Any], fragment: str) -> None:
    errors = errors_of(config(components=[component(params=params)]))

    assert any(fragment in e for e in errors), errors


def test_accepts_components_that_each_use_their_own_slot() -> None:
    parsed = PrioritizerConfig.from_mapping(
        config(components=[component(), component(slot="i2", criterion="timeliness")])
    )

    assert [c.slot for c in parsed.components] == ["i1", "i2"]


@pytest.mark.parametrize("weight", [0, 0.25, 1])
def test_accepts_a_weight_from_zero_to_one_inclusive(weight: float) -> None:
    parsed = PrioritizerConfig.from_mapping(config(components=[component(weight=weight)]))

    assert parsed.components[0].weight == weight


@pytest.mark.parametrize(
    "level", ["c10_site_uuid", "c20_health_area_uuid", "c30_supervisor_area_uuid"]
)
def test_accepts_each_pool_level_the_schema_declares(level: str) -> None:
    assert PrioritizerConfig.from_mapping(config(peer_pool_level=level)).peer_pool_level == level


def test_rejects_country_as_a_pool_level() -> None:
    assert any("peer_pool_level" in e for e in errors_of(config(peer_pool_level="country")))
