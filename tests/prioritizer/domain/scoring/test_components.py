from typing import Any

import pytest

from prioritizer.domain.config import PrioritizerConfig
from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month
from prioritizer.domain.scoring.components import component_ns

M = Month(2026, 4)
PLACE = ChwPlacement("a", None, None, "s", None, None, None, "h", None, "site", None, "mali")


def row(chw: str, month: Month = M, **values: float | None) -> ChwMonth:
    return ChwMonth(month, chw, None, PLACE, values)


def spec(**component: Any) -> Any:
    base = {"indicator_id": "x", "criterion": "c", "weight": 1}
    return PrioritizerConfig.from_mapping(
        {"config_version": "1", "components": [base | component]}
    ).components[0]


def histories(*rows: ChwMonth) -> dict[str, dict[Month, ChwMonth]]:
    result: dict[str, dict[Month, ChwMonth]] = {}
    for r in rows:
        result.setdefault(r.chw_id, {})[r.month] = r
    return result


def test_identity_percentile_ranks_the_slot_within_the_month() -> None:
    component = spec(slot="i1", normalization="percentile", params={"direction": "lower_is_need"})
    hist = histories(row("a", i1=0.9), row("b", i1=0.5), row("c", i1=None))

    ns = component_ns(component, hist, M)

    assert ns["a"].n == 0.0
    assert ns["b"].n == 1.0
    assert ns["c"].n is None


def test_a_chw_without_a_row_in_the_month_is_absent() -> None:
    component = spec(slot="i1", normalization="direct")
    hist = histories(row("a", i1=0.3), row("b", month=M.minus(1), i1=0.5))

    ns = component_ns(component, hist, M)

    assert ns["a"].n == 0.3
    assert ns["b"].n is None


def test_reaccreditation_reads_score_and_months_since_exam() -> None:
    component = spec(
        slot="i5",
        normalization="direct",
        params={
            "transform": "reaccreditation",
            "months_since_slot": "i6",
            "pass_threshold": 14,
            "min_score": 0,
            "max_score": 20,
            "half_life_months": 3,
        },
    )
    ns = component_ns(component, histories(row("a", i5=7.0, i6=3.0)), M)

    assert ns["a"].n == pytest.approx(0.4)
    assert ns["a"].breakdown == pytest.approx(
        {"severity": 0.8, "decay": 0.5, "score": 7.0, "months_since_exam": 3.0}
    )


def test_objective_uses_the_last_three_months_of_the_chw() -> None:
    component = spec(
        slot="i7", normalization="direct", params={"transform": "objective", "max_score": 20}
    )
    hist = histories(
        row("a", month=M.minus(3), i7=0.0),
        row("a", month=M.minus(2), i7=20.0),
        row("a", month=M.minus(1), i7=None),
        row("a", i7=10.0),
    )

    ns = component_ns(component, hist, M)

    assert ns["a"].breakdown == pytest.approx({"g_month": 0.5, "g_avg_3m": 0.75})
    assert ns["a"].n == pytest.approx(1 - (0.7 * 0.5 + 0.3 * 0.75))


def test_feedback_smooths_toward_the_pool_rate_then_normalizes() -> None:
    component = spec(
        slot="i8",
        normalization="direct",
        params={"transform": "feedback", "confidence_slot": "i9", "alpha": 4},
    )
    hist = histories(row("a", i8=3.0, i9=4.0), row("b", i8=1.0, i9=4.0), row("c", i8=0.0, i9=0.0))

    ns = component_ns(component, hist, M)

    assert ns["a"].n == pytest.approx((3.0 + 4 * 0.5) / 8)
    assert ns["b"].n == pytest.approx((1.0 + 4 * 0.5) / 8)
    assert ns["c"].n is None
    assert ns["a"].breakdown == pytest.approx({"smoothed_negativity": 0.625, "prior": 0.5})


def test_feedback_uses_a_configured_prior() -> None:
    component = spec(
        slot="i8",
        normalization="direct",
        params={"transform": "feedback", "confidence_slot": "i9", "alpha": 4, "prior": 0.1},
    )

    ns = component_ns(component, histories(row("a", i8=1.0, i9=1.0)), M)

    assert ns["a"].n == pytest.approx((1.0 + 0.4) / 5)
