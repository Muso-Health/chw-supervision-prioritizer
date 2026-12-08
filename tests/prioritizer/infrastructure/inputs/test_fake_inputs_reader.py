import json
from dataclasses import replace
from pathlib import Path

import pytest

from prioritizer.application.errors import InputsUnavailable
from prioritizer.domain.inputs import ChwMonth, Month
from prioritizer.infrastructure.inputs.fake_reader import FakeInputsReader
from prioritizer.infrastructure.inputs.synthetic import generate_rows, synthetic_records

END = Month(2026, 11)


def site(row: ChwMonth) -> str:
    assert row.placement.site_uuid is not None
    return row.placement.site_uuid


async def test_reads_the_pool_and_the_window_only() -> None:
    rows = generate_rows(seed=7, end=END)
    pool = site(rows[0])
    reader = FakeInputsReader(rows)

    read = await reader.read("c10_site_uuid", pool, END.window(2))

    assert read
    assert {r.placement.site_uuid for r in read} == {pool}
    assert {r.month for r in read} <= set(END.window(2))


async def test_an_unknown_pool_reads_nothing() -> None:
    reader = FakeInputsReader(generate_rows(seed=7, end=END))

    assert await reader.read("c10_site_uuid", "nowhere", END.window(6)) == []


async def test_loads_rows_from_a_seed_file(tmp_path: Path) -> None:
    rows = generate_rows(seed=3, end=END)
    path = tmp_path / "rows.json"
    path.write_text(json.dumps(synthetic_records(rows)))

    reader = FakeInputsReader.from_file(path)
    read = await reader.read("c10_site_uuid", site(rows[0]), END.window(6))

    assert read
    assert {r.placement.country for r in read} == {rows[0].placement.country}


async def test_returns_every_window_row_of_the_pool_chws_even_without_the_pool_key() -> None:
    rows = generate_rows(seed=7, end=END, months=2)
    first = rows[0]
    hole = replace(
        next(r for r in rows if r.chw_id == first.chw_id and r.month == END),
        placement=replace(first.placement, site_uuid=None),
    )
    rows = [hole if (r.chw_id, r.month) == (hole.chw_id, END) else r for r in rows]

    read = await FakeInputsReader(rows).read("c10_site_uuid", site(first), END.window(2))

    assert hole in read
    assert {r.placement.site_uuid for r in read} == {first.placement.site_uuid, None}


async def test_a_file_row_without_a_not_null_column_fails_the_read(tmp_path: Path) -> None:
    records = synthetic_records(generate_rows(seed=3, end=END, months=1))
    records[1]["definition_created_at"] = None
    path = tmp_path / "rows.json"
    path.write_text(json.dumps(records))

    reader = FakeInputsReader.from_file(path)

    with pytest.raises(InputsUnavailable, match="definition_created_at"):
        await reader.read("c10_site_uuid", records[0]["c10_site_uuid"], END.window(1))
