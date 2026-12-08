from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest

from prioritizer.application.compute_priority.command import PrioritizeCommand
from prioritizer.application.compute_priority.handler import ComputePriority
from prioritizer.application.errors import (
    ConfigInvalid,
    InvalidRequest,
    PoolNotFound,
)
from prioritizer.domain.config import PrioritizerConfig
from prioritizer.domain.errors import InvalidConfig
from prioritizer.domain.inputs import ChwMonth, ChwPlacement, Month

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
M = Month(2026, 4)
CONFIG = PrioritizerConfig.from_mapping(
    {
        "config_version": "3",
        "components": [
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
        ],
    }
)


def row(
    chw: str,
    month: Month = M,
    site: str | None = "site1",
    area: str | None = "s1",
    **values: float | None,
) -> ChwMonth:
    placement = ChwPlacement(
        "a", None, None, area, "Area 1", None, None, "h", None, site, None, "rci"
    )
    return ChwMonth(month, chw, None, placement, values)


class StubReader:
    def __init__(self, rows: list[ChwMonth]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, str, tuple[Month, ...]]] = []

    async def read(self, pool_level: str, pool_id: str, months: Sequence[Month]) -> list[ChwMonth]:
        self.calls.append((pool_level, pool_id, tuple(months)))
        members = {r.chw_id for r in self.rows if r.level(pool_level) == pool_id}
        return [r for r in self.rows if r.chw_id in members and r.month in months]


class StubConfig:
    def __init__(self, config: PrioritizerConfig | Exception) -> None:
        self.config = config

    async def active(self) -> PrioritizerConfig:
        if isinstance(self.config, Exception):
            raise self.config
        return self.config


class FixedClock:
    def now(self) -> datetime:
        return NOW


def handler(rows: list[ChwMonth], config: Any = CONFIG) -> tuple[ComputePriority, StubReader]:
    reader = StubReader(rows)
    return ComputePriority(reader, StubConfig(config), FixedClock(), history_months=6), reader


async def test_ranks_the_pool_of_the_month_and_echoes_the_query() -> None:
    compute, reader = handler([row("a", i1=0.2, i2=0.4), row("b", i1=0.9, i2=0.9)])

    response = await compute(PrioritizeCommand(pool_id="site1", month="2026-04"))

    assert reader.calls == [("c10_site_uuid", "site1", M.window(6))]
    assert response.month == "2026-04"
    assert response.pool_level == "c10_site_uuid"
    assert response.pool_id == "site1"
    assert response.model == "naive"
    assert response.config_version == "3"
    assert response.excluded_criteria == ()
    assert response.generated_at == NOW
    assert [r.chw_id for r in response.ranking] == ["b", "a"]
    assert response.ranking[0].contributions[0].indicator_id in ("ind-1", "ind-2")


async def test_each_ranked_chw_carries_its_hierarchy_and_country() -> None:
    compute, _ = handler([row("a", i1=0.2, i2=0.4)])

    hierarchy = (
        (await compute(PrioritizeCommand(pool_id="site1", month="2026-04"))).ranking[0].hierarchy
    )

    assert hierarchy.country == "rci"
    assert hierarchy.c10_site_uuid == "site1"
    assert hierarchy.c20_health_area_uuid == "h"
    assert hierarchy.c30_supervisor_area_uuid == "s1"
    assert hierarchy.c30_supervisor_area_name == "Area 1"
    assert hierarchy.c40_chw_area_uuid == "a"


async def test_the_model_can_be_overridden_per_request() -> None:
    rows = [row("a", month=m, i1=v, i2=v) for m, v in zip(M.window(3), [0, 1, 1], strict=True)]
    compute, _ = handler(rows)

    response = await compute(PrioritizeCommand(pool_id="site1", month="2026-04", model="ewma"))

    assert response.model == "ewma"
    assert response.ranking[0].priority_score == pytest.approx(0.75)


async def test_excluded_criteria_are_echoed_and_dropped() -> None:
    compute, _ = handler([row("a", i1=0.2, i2=0.9)])

    response = await compute(
        PrioritizeCommand(pool_id="site1", month="2026-04", excluded_criteria=("stock",))
    )

    assert response.excluded_criteria == ("stock",)
    assert [c.criterion for c in response.ranking[0].contributions] == ["coverage"]


async def test_the_chw_filter_limits_the_ranking() -> None:
    compute, _ = handler([row("a", i1=0.2, i2=0.4), row("b", i1=0.9, i2=0.9)])

    response = await compute(PrioritizeCommand(pool_id="site1", month="2026-04", chw_ids=("a",)))

    assert [r.chw_id for r in response.ranking] == ["a"]


@pytest.mark.parametrize(
    ("command", "fragment"),
    [
        (PrioritizeCommand(pool_id="site1", month="April"), "month"),
        (PrioritizeCommand(pool_id="site1", month="2026-04", model="arima"), "model"),
        (
            PrioritizeCommand(pool_id="site1", month="2026-04", excluded_criteria=("x",)),
            "excluded_criteria",
        ),
        (
            PrioritizeCommand(
                pool_id="site1", month="2026-04", excluded_criteria=("coverage", "stock")
            ),
            "excluded_criteria",
        ),
        (PrioritizeCommand(pool_id=" ", month="2026-04"), "pool_id"),
    ],
)
async def test_rejects_an_invalid_request(command: PrioritizeCommand, fragment: str) -> None:
    compute, _ = handler([row("a", i1=0.2, i2=0.4)])

    with pytest.raises(InvalidRequest, match=fragment):
        await compute(command)


async def test_a_pool_without_rows_in_the_month_is_not_found() -> None:
    compute, _ = handler([row("a", month=M.minus(1), i1=0.2, i2=0.4)])

    with pytest.raises(PoolNotFound):
        await compute(PrioritizeCommand(pool_id="site1", month="2026-04"))


async def test_an_invalid_config_surfaces_as_config_invalid() -> None:
    compute, _ = handler([], config=InvalidConfig(("components: a non-empty list",)))

    with pytest.raises(ConfigInvalid):
        await compute(PrioritizeCommand(pool_id="site1", month="2026-04"))


async def test_unplaceable_chws_are_skipped_and_the_rest_ranked() -> None:
    rows = [
        row("a", i1=0.2, i2=0.4),
        row("b", area=None, i1=0.9, i2=0.9),
        row("c", month=M.minus(1), i1=0.5, i2=0.5),
        row("c", site=None, i1=0.5, i2=0.5),
    ]
    compute, _ = handler(rows)

    response = await compute(PrioritizeCommand(pool_id="site1", month="2026-04"))

    assert [r.chw_id for r in response.ranking] == ["a"]
    assert [(s.chw_id, s.reason) for s in response.skipped] == [
        ("b", "missing_ranking_unit"),
        ("c", "missing_peer_pool_key"),
    ]


async def test_a_pool_whose_chws_are_all_skipped_answers_with_an_empty_ranking() -> None:
    compute, _ = handler([row("b", area=None, i1=0.9, i2=0.9)])

    response = await compute(PrioritizeCommand(pool_id="site1", month="2026-04"))

    assert response.ranking == ()
    assert [s.chw_id for s in response.skipped] == ["b"]


async def test_a_ranked_chw_carries_null_hierarchy_fields_as_none() -> None:
    compute, _ = handler([row("a", i1=0.2, i2=0.4)])

    [ranked] = (await compute(PrioritizeCommand(pool_id="site1", month="2026-04"))).ranking

    assert ranked.chw_name is None
    assert ranked.hierarchy.c10_site_name is None
    assert "partial_data" in ranked.flags
