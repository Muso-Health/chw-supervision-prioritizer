import json
from pathlib import Path

from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.fake_reader import FakeInputsReader
from prioritizer.infrastructure.inputs.synthetic import generate_rows, synthetic_records

END = Month(2026, 11)


async def test_reads_the_pool_and_the_window_only() -> None:
    rows = generate_rows(seed=7, end=END)
    site = rows[0].placement.site_uuid
    reader = FakeInputsReader(rows)

    read = await reader.read("c10_site_uuid", site, END.window(2))

    assert read
    assert {r.placement.site_uuid for r in read} == {site}
    assert {r.month for r in read} <= set(END.window(2))


async def test_an_unknown_pool_reads_nothing() -> None:
    reader = FakeInputsReader(generate_rows(seed=7, end=END))

    assert await reader.read("c10_site_uuid", "nowhere", END.window(6)) == []


async def test_loads_rows_from_a_seed_file(tmp_path: Path) -> None:
    rows = generate_rows(seed=3, end=END)
    path = tmp_path / "rows.json"
    path.write_text(json.dumps(synthetic_records(rows)))

    reader = FakeInputsReader.from_file(path)
    read = await reader.read("c10_site_uuid", rows[0].level("c10_site_uuid"), END.window(6))

    assert read
    assert {r.placement.country for r in read} == {rows[0].placement.country}
