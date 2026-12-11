from typing import Any

import pytest

from prioritizer.domain.config import PredictorModel, PredictorSpec, PrioritizerConfig
from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month
from prioritizer.domain.ranking import RankedChw, rank_pool

M = Month(2026, 4)


def place(area: str) -> ChwPlacement:
    return ChwPlacement(
        "a", None, None, area, f"Area {area}", None, None, "h", None, "site", None, "mali"
    )


def row(chw: str, area: str = "s1", month: Month = M, **values: float | None) -> ChwMonth:
    return ChwMonth(month, chw, f"CHW {chw}", place(area), values)


def full(chw: str, **overrides: Any) -> ChwMonth:
    """A row with every hierarchy field present; overrides null some of them."""
    fields: dict[str, Any] = {
        "chw_area_uuid": "a",
        "chw_area_name": "Area a",
        "cscom_area": "CSCOM",
        "supervisor_area_uuid": "s1",
        "supervisor_area_name": "Area s1",
        "supervisor_uuid": "sup",
        "supervisor_name": "Supervisor",
        "health_area_uuid": "h",
        "health_area_name": "Health h",
        "site_uuid": "site",
        "site_name": "Site",
        "country": "mali",
    }
    name = overrides.pop("chw_name", f"CHW {chw}")
    values = {"i1": overrides.pop("i1", 0.5), "i2": overrides.pop("i2", 0.5)}
    return ChwMonth(M, chw, name, ChwPlacement(**(fields | overrides)), values)


def ranked(*args: Any, **kwargs: Any) -> tuple[RankedChw, ...]:
    return rank_pool(*args, **kwargs).ranking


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

    ranking = ranked(config(), rows, M, NAIVE)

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
    ranking = ranked(config(), [row("a", "s2", i1=0.5, i2=0.5)], M, NAIVE)

    assert ranking[0].placement == place("s2")
    assert ranking[0].placement.country == "mali"


def test_ties_rank_by_chw_id() -> None:
    ranking = ranked(config(), [row("z", i1=0.5, i2=0.5), row("y", i1=0.5, i2=0.5)], M, NAIVE)

    assert [r.chw_id for r in ranking] == ["y", "z"]


def test_contributions_sum_to_the_priority_score() -> None:
    ranking = ranked(config(), [row("a", i1=0.3, i2=0.9)], M, NAIVE)

    top = ranking[0]
    assert sum(c.contribution for c in top.contributions) == top.priority_score
    assert [c.criterion for c in top.contributions] == ["stock", "coverage"]


def test_excluded_and_absent_criteria_are_kept_apart() -> None:
    ranking = ranked(config(), [row("a", i1=None, i2=0.4)], M, NAIVE, excluded=frozenset({"stock"}))

    assert ranking[0].contributions == ()
    assert ranking[0].absent_criteria == ("coverage",)
    assert ranking[0].priority_score == 0.0
    assert "no_data" in ranking[0].flags


def test_a_chw_missing_a_component_is_flagged_partial() -> None:
    ranking = ranked(config(), [row("a", i1=None, i2=0.4)], M, NAIVE)

    assert ranking[0].absent_criteria == ("coverage",)
    assert ranking[0].priority_score == pytest.approx(0.4)
    assert "partial_data" in ranking[0].flags


def test_only_chws_active_in_the_month_are_ranked() -> None:
    rows = [row("a", i1=0.1, i2=0.1), row("gone", month=M.minus(1), i1=0.9, i2=0.9)]

    assert [r.chw_id for r in ranked(config(), rows, M, NAIVE)] == ["a"]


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

    ranking = ranked(percentile, rows, M, NAIVE, chw_ids=frozenset({"b"}))

    assert [r.chw_id for r in ranking] == ["b"]
    assert ranking[0].priority_score == 0.5


def history(chw: str, values: list[float]) -> list[ChwMonth]:
    months = M.window(len(values))
    return [row(chw, month=m, i1=v, i2=v) for m, v in zip(months, values, strict=True)]


def test_the_predictor_runs_over_each_chw_history() -> None:
    rows = history("a", [0.0, 1.0, 1.0])

    ranking = ranked(config(), rows, M, PredictorSpec(PredictorModel.EWMA, {"lambda": 0.5}))

    assert ranking[0].priority_score == pytest.approx(0.75)
    assert ranking[0].contributions[0].breakdown == {"observed_n": 1.0}
    assert sum(c.contribution for c in ranking[0].contributions) == ranking[0].priority_score
    assert "short_history_fallback" not in ranking[0].flags


def test_a_short_history_falls_back_to_naive_and_is_flagged() -> None:
    rows = history("a", [0.0, 0.8])

    ranking = ranked(config(), rows, M, PredictorSpec(PredictorModel.HOLT))

    assert ranking[0].priority_score == pytest.approx(0.8)
    assert "short_history_fallback" in ranking[0].flags


def test_naive_scores_the_reference_month() -> None:
    rows = history("a", [0.9, 0.1, 0.3])

    assert ranked(config(), rows, M, NAIVE)[0].priority_score == pytest.approx(0.3)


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

    ranking = ranked(percentile, rows, M, NAIVE)

    assert {r.chw_id: r.priority_score for r in ranking} == {"a": 0.0, "b": 1.0}


def test_a_chw_without_a_ranking_unit_is_skipped_and_the_rest_ranked() -> None:
    result = rank_pool(config(), [full("a"), full("b", supervisor_area_uuid=None)], M, NAIVE)

    assert [r.chw_id for r in result.ranking] == ["a"]
    assert [(s.chw_id, s.reason) for s in result.skipped] == [("b", "missing_ranking_unit")]


def test_a_chw_without_the_active_pool_key_is_skipped() -> None:
    rows = [full("a"), full("b", site_uuid=None)]

    result = rank_pool(config(), rows, M, NAIVE, pool_id="site")

    assert [r.chw_id for r in result.ranking] == ["a"]
    assert [(s.chw_id, s.reason) for s in result.skipped] == [("b", "missing_peer_pool_key")]


def test_the_pool_key_that_matters_is_the_active_level() -> None:
    by_health_area = config(peer_pool_level="c20_health_area_uuid")
    rows = [full("a", site_uuid=None), full("b", health_area_uuid=None)]

    result = rank_pool(by_health_area, rows, M, NAIVE, pool_id="h")

    assert [r.chw_id for r in result.ranking] == ["a"]
    assert "partial_data" in result.ranking[0].flags
    assert result.ranking[0].placement.site_uuid is None
    assert [(s.chw_id, s.reason) for s in result.skipped] == [("b", "missing_peer_pool_key")]


def test_a_missing_pool_key_is_reported_before_a_missing_ranking_unit() -> None:
    rows = [full("a"), full("b", site_uuid=None, supervisor_area_uuid=None)]

    result = rank_pool(config(), rows, M, NAIVE, pool_id="site")

    assert [(s.chw_id, s.reason) for s in result.skipped] == [("b", "missing_peer_pool_key")]


@pytest.mark.parametrize(
    "missing",
    [
        {"chw_name": None},
        {"chw_area_uuid": None, "chw_area_name": None},
        {"cscom_area": None},
        {"supervisor_uuid": None},
        {"supervisor_name": None},
        {"site_name": None},
        {"health_area_uuid": None},
    ],
)
def test_a_chw_missing_only_names_or_non_key_ids_is_ranked_as_partial_data(
    missing: dict[str, Any],
) -> None:
    result = rank_pool(config(), [full("a", **missing)], M, NAIVE, pool_id="site")

    [ranked_chw] = result.ranking
    assert "partial_data" in ranked_chw.flags
    assert ranked_chw.absent_criteria == ()
    assert result.skipped == ()
    for field, value in missing.items():
        holder = ranked_chw if field == "chw_name" else ranked_chw.placement
        assert getattr(holder, field) is value is None


def test_a_complete_row_is_not_partial() -> None:
    assert rank_pool(config(), [full("a")], M, NAIVE).ranking[0].flags == ()


def test_rows_of_another_pool_are_neither_ranked_nor_skipped() -> None:
    result = rank_pool(
        config(), [full("a"), full("b", site_uuid="other")], M, NAIVE, pool_id="site"
    )

    assert [r.chw_id for r in result.ranking] == ["a"]
    assert result.skipped == ()


def test_a_chw_without_a_ranking_unit_still_counts_as_a_peer() -> None:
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
    rows = [full("a", i1=0.1), full("b", i1=0.9, supervisor_area_uuid=None)]

    result = rank_pool(percentile, rows, M, NAIVE)

    assert result.ranking[0].priority_score == 0.0


def test_a_history_month_without_the_pool_key_is_left_out_of_the_history() -> None:
    def at(chw: str, month: Month, **overrides: Any) -> ChwMonth:
        return ChwMonth(month, chw, f"CHW {chw}", full(chw, **overrides).placement, {"i1": 0.5})

    rows = [
        *(at("a", m) for m in M.window(3)),
        at("b", M.minus(2)),
        at("b", M.minus(1), site_uuid=None),
        at("b", M),
    ]

    result = rank_pool(config(), rows, M, PredictorSpec(PredictorModel.HOLT), pool_id="site")

    flags = {r.chw_id: r.flags for r in result.ranking}
    assert "short_history_fallback" not in flags["a"]
    assert "short_history_fallback" in flags["b"]
    assert result.skipped == ()


def test_the_chw_filter_also_limits_the_skipped() -> None:
    rows = [full("a"), full("b", supervisor_area_uuid=None), full("c", supervisor_area_uuid=None)]

    result = rank_pool(config(), rows, M, NAIVE, chw_ids=frozenset({"a", "b"}))

    assert [s.chw_id for s in result.skipped] == ["b"]


def test_a_zero_weight_component_leaves_the_ranking_unchanged() -> None:
    rows = [row("x", i1=0.9, i2=0.1), row("y", i1=0.2, i2=0.8)]
    with_zero = config(
        components=[
            {"slot": "i1", "indicator_id": "ind-1", "criterion": "coverage", "weight": 1,
             "normalization": "direct"},
            {"slot": "i2", "indicator_id": "ind-2", "criterion": "stock", "weight": 0,
             "normalization": "direct"},
        ]
    )  # fmt: skip

    zero = ranked(with_zero, rows, M, NAIVE)
    reference = ranked(with_zero, rows, M, NAIVE, excluded=frozenset({"stock"}))

    assert [(r.chw_id, r.rank, r.priority_score) for r in zero] == [
        (r.chw_id, r.rank, r.priority_score) for r in reference
    ]
    assert [c.contribution for r in zero for c in r.contributions if c.criterion == "stock"] == [
        0,
        0,
    ]
