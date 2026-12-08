from typing import Any

import pytest

from prioritizer.domain.config import PredictorModel, PredictorSpec, PrioritizerConfig
from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month
from prioritizer.domain.ranking import rank_pool

M = Month(2026, 4)


def place(area: str) -> ChwPlacement:
    return ChwPlacement(
        "a", None, None, area, f"Area {area}", None, None, "h", None, "site", None, "mali"
    )


def row(chw: str, area: str = "s1", month: Month = M, **values: float | None) -> ChwMonth:
    return ChwMonth(month, chw, f"CHW {chw}", place(area), values)


def config(**overrides: Any) -> PrioritizerConfig:
    components = [
        {
            "slot": "i1",
            "indicator_id": "ind-1",
            "criterion": "coverage",
            "weight": 1,
            "normalization": "direct",
        },
        {
            "slot": "i2",
            "indicator_id": "ind-2",
            "criterion": "stock",
            "weight": 1,
            "normalization": "direct",
        },
    ]
    return PrioritizerConfig.from_mapping(
        {"config_version": "1", "components": components} | overrides
    )


NAIVE = PredictorSpec()


def test_ranks_by_priority_within_each_supervisor_area() -> None:
    rows = [
        row("a", "s1", i1=0.2, i2=0.2),
        row("b", "s1", i1=0.8, i2=0.6),
        row("c", "s2", i1=0.1, i2=0.1),
        row("d", "s2", i1=0.5, i2=0.5),
    ]

    ranking = rank_pool(config(), rows, M, NAIVE)

    assert [(r.chw_id, r.ranking_unit_id, r.rank) for r in ranking] == [
        ("b", "s1", 1),
        ("a", "s1", 2),
        ("d", "s2", 1),
        ("c", "s2", 2),
    ]
    assert ranking[0].priority_score == pytest.approx(0.7)
    assert ranking[0].chw_name == "CHW b"
    assert ranking[0].ranking_unit_name == "Area s1"


def test_each_ranked_chw_carries_its_hierarchy() -> None:
    ranking = rank_pool(config(), [row("a", "s2", i1=0.5, i2=0.5)], M, NAIVE)

    assert ranking[0].placement == place("s2")
    assert ranking[0].placement.country == "mali"


def test_ties_rank_by_chw_id() -> None:
    ranking = rank_pool(config(), [row("z", i1=0.5, i2=0.5), row("y", i1=0.5, i2=0.5)], M, NAIVE)

    assert [r.chw_id for r in ranking] == ["y", "z"]


def test_contributions_sum_to_the_priority_score() -> None:
    ranking = rank_pool(config(), [row("a", i1=0.3, i2=0.9)], M, NAIVE)

    top = ranking[0]
    assert sum(c.contribution for c in top.contributions) == top.priority_score
    assert [c.criterion for c in top.contributions] == ["stock", "coverage"]


def test_excluded_and_absent_criteria_are_kept_apart() -> None:
    ranking = rank_pool(
        config(), [row("a", i1=None, i2=0.4)], M, NAIVE, excluded=frozenset({"stock"})
    )

    assert ranking[0].contributions == ()
    assert ranking[0].absent_criteria == ("coverage",)
    assert ranking[0].priority_score == 0.0
    assert "no_data" in ranking[0].flags


def test_a_chw_missing_a_component_is_flagged_partial() -> None:
    ranking = rank_pool(config(), [row("a", i1=None, i2=0.4)], M, NAIVE)

    assert ranking[0].absent_criteria == ("coverage",)
    assert ranking[0].priority_score == pytest.approx(0.4)
    assert "partial_data" in ranking[0].flags


def test_only_chws_active_in_the_month_are_ranked() -> None:
    rows = [row("a", i1=0.1, i2=0.1), row("gone", month=M.minus(1), i1=0.9, i2=0.9)]

    assert [r.chw_id for r in rank_pool(config(), rows, M, NAIVE)] == ["a"]


def test_chw_filter_restricts_output_but_not_the_peer_pool() -> None:
    percentile = config(
        components=[
            {
                "slot": "i1",
                "indicator_id": "ind-1",
                "criterion": "coverage",
                "weight": 1,
                "normalization": "percentile",
            }
        ]
    )
    rows = [row("a", i1=1.0), row("b", i1=2.0), row("c", i1=3.0)]

    ranking = rank_pool(percentile, rows, M, NAIVE, chw_ids=frozenset({"b"}))

    assert [r.chw_id for r in ranking] == ["b"]
    assert ranking[0].priority_score == 0.5


def history(chw: str, values: list[float]) -> list[ChwMonth]:
    months = M.window(len(values))
    return [row(chw, month=m, i1=v, i2=v) for m, v in zip(months, values, strict=True)]


def test_the_predictor_runs_over_each_chw_history() -> None:
    rows = history("a", [0.0, 1.0, 1.0])

    ranking = rank_pool(config(), rows, M, PredictorSpec(PredictorModel.EWMA, {"lambda": 0.5}))

    assert ranking[0].priority_score == pytest.approx(0.75)
    assert ranking[0].contributions[0].breakdown == {"observed_n": 1.0}
    assert sum(c.contribution for c in ranking[0].contributions) == ranking[0].priority_score
    assert "short_history_fallback" not in ranking[0].flags


def test_a_short_history_falls_back_to_naive_and_is_flagged() -> None:
    rows = history("a", [0.0, 0.8])

    ranking = rank_pool(config(), rows, M, PredictorSpec(PredictorModel.HOLT))

    assert ranking[0].priority_score == pytest.approx(0.8)
    assert "short_history_fallback" in ranking[0].flags


def test_naive_scores_the_reference_month() -> None:
    rows = history("a", [0.9, 0.1, 0.3])

    assert rank_pool(config(), rows, M, NAIVE)[0].priority_score == pytest.approx(0.3)


def test_normalization_is_per_month_within_the_pool() -> None:
    percentile = config(
        components=[
            {
                "slot": "i1",
                "indicator_id": "ind-1",
                "criterion": "coverage",
                "weight": 1,
                "normalization": "percentile",
            }
        ]
    )
    rows = [
        row("a", month=M.minus(1), i1=10.0),
        row("b", month=M.minus(1), i1=0.0),
        row("a", i1=1.0),
        row("b", i1=2.0),
    ]

    ranking = rank_pool(percentile, rows, M, NAIVE)

    assert {r.chw_id: r.priority_score for r in ranking} == {"a": 0.0, "b": 1.0}
