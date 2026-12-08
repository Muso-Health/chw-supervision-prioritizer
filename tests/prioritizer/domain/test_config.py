from typing import Any

import pytest

from prioritizer.domain.config import (
    ComponentSpec,
    Normalization,
    PredictorModel,
    PrioritizerConfig,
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
        (config(components=[component(weight=0)]), "weight"),
        (config(components=[component(weight="x")]), "weight"),
        (config(components=[component(normalization="zscore")]), "normalization"),
        (config(components=[component(indicator_id="")]), "indicator_id"),
        (config(components=[component(), component(slot="i2")]), "duplicate criterion"),
        (config(components=[component(params={"direction": "up"})]), "direction"),
        (config(components=["nope"]), "components[0]"),
    ],
)
def test_rejects_invalid_config_naming_the_field(data: dict[str, Any], fragment: str) -> None:
    errors = errors_of(data)

    assert any(fragment in e for e in errors), errors


def test_rejects_a_non_mapping() -> None:
    with pytest.raises(InvalidConfig):
        PrioritizerConfig.from_mapping([])  # type: ignore[arg-type]
