from collections.abc import Iterable, Mapping
from typing import Any

import pytest

from prioritizer.application.errors import InputsUnavailable
from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.bigquery_reader import BigQueryInputsReader
from tests.prioritizer.infrastructure.inputs.test_records import CANONICAL, record


class RecordingRunner:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, sql: str, params: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
        self.calls.append((sql, dict(params)))
        return self.rows


async def test_queries_the_pool_and_window_with_parameters() -> None:
    runner = RecordingRunner([record()])
    reader = BigQueryInputsReader(runner, table="proj.ds.chw_priority_inputs")

    rows = await reader.read("c10_site_uuid", "site1", Month(2026, 4).window(3))

    sql, params = runner.calls[0]
    assert "`proj.ds.chw_priority_inputs`" in sql
    assert "c10_site_uuid = @pool_id" in sql
    assert "c40_chw_id IN (" in sql
    assert "site1" not in sql
    assert params == {"pool_id": "site1", "start": "2026-02-01", "end": "2026-04-01"}
    assert "QUALIFY" in sql
    assert rows[0].chw_id == "chw1"


async def test_refuses_a_pool_level_outside_the_hierarchy() -> None:
    reader = BigQueryInputsReader(RecordingRunner([]), table="p.d.t")
    with pytest.raises(ValueError):
        await reader.read("1=1; DROP", "x", Month(2026, 4).window(1))


async def test_a_query_failure_is_unavailable() -> None:
    def failing(sql: str, params: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
        raise RuntimeError("quota")

    reader = BigQueryInputsReader(failing, table="p.d.t")
    with pytest.raises(InputsUnavailable):
        await reader.read("c10_site_uuid", "x", Month(2026, 4).window(1))


async def test_selects_the_canonical_columns_in_order() -> None:
    runner = RecordingRunner([record(country="rci")])
    reader = BigQueryInputsReader(runner, table="p.d.t")

    rows = await reader.read("c10_site_uuid", "site1", Month(2026, 4).window(1))

    select = runner.calls[0][0].split("\n")[0]
    assert select == f"SELECT {', '.join(CANONICAL)}"
    assert rows[0].placement.country == "rci"


async def test_a_malformed_row_is_unavailable() -> None:
    reader = BigQueryInputsReader(RecordingRunner([record(computed_at=None)]), table="p.d.t")
    with pytest.raises(InputsUnavailable, match="computed_at"):
        await reader.read("c10_site_uuid", "site1", Month(2026, 4).window(1))


async def test_returns_the_pool_chws_rows_even_without_the_pool_key() -> None:
    runner = RecordingRunner([record(), record(c10_site_uuid=None, c40_chw_id="chw2")])
    reader = BigQueryInputsReader(runner, table="p.d.t")

    rows = await reader.read("c10_site_uuid", "site1", Month(2026, 4).window(1))

    sql = runner.calls[0][0]
    membership = sql[sql.index("c40_chw_id IN (") :]
    assert "c10_site_uuid = @pool_id" in membership
    assert [r.placement.site_uuid for r in rows] == ["site1", None]
