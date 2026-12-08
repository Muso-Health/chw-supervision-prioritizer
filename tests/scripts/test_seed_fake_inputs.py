import asyncio
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from config.container import Container
from config.settings import Settings
from prioritizer.domain.inputs import Month
from prioritizer.infrastructure.inputs.bigquery_export import FakeWarehouse
from prioritizer.infrastructure.inputs.records import row_from_record

ROOT = Path(__file__).resolve().parents[2]


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "seed_fake_inputs", ROOT / "scripts/seed_fake_inputs.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_writes_deterministic_fact_table_records(tmp_path: Path) -> None:
    seed = _load()
    first, second = tmp_path / "a.json", tmp_path / "b.json"

    assert seed.main(["--out", str(first), "--end-month", "2026-06", "--months", "4"]) == 0
    seed.main(["--out", str(second), "--end-month", "2026-06", "--months", "4"])

    records = json.loads(first.read_text())
    assert first.read_text() == second.read_text()
    assert {r["month"] for r in records} == {"2026-03-01", "2026-04-01", "2026-05-01", "2026-06-01"}
    assert {r["country"] for r in records} == {"mali", "rci"}
    assert row_from_record(records[0]).chw_id == records[0]["c40_chw_id"]


def test_exports_the_fake_readers_rows_to_bigquery_with_the_settings_defaults(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PRIORITIZER_BIGQUERY_PROJECT", "proj")
    monkeypatch.setenv("PRIORITIZER_BIGQUERY_DATASET", "ds")
    warehouse = FakeWarehouse()

    assert _load().main(["--to-bigquery"], warehouse=warehouse) == 0

    table_id = "proj.ds.mali_rci_c40_chw_level_supervision_priority_inputs"
    loaded = [row_from_record(r) for r in warehouse.tables[table_id].rows]
    settings = Settings()
    end = Month.parse(settings.fake_end_month)
    reader = Container.from_settings(settings).inputs_reader
    sites = {s for r in loaded if (s := r.placement.site_uuid) is not None}
    expected = [row for site in sorted(sites) for row in await_read(reader, site, end.window(24))]
    assert sorted(loaded, key=_key) == sorted(expected, key=_key)
    assert {r.placement.country for r in loaded} == {"mali", "rci"}
    assert warehouse.datasets == {"proj.ds": "EU"}
    assert table_id in capsys.readouterr().out


def test_the_flags_override_the_settings() -> None:
    warehouse = FakeWarehouse()

    code = _load().main(
        [
            "--to-bigquery",
            "--project",
            "p",
            "--dataset",
            "d",
            "--table",
            "t",
            "--location",
            "europe-west1",
            "--months",
            "2",
            "--replace",
        ],
        warehouse=warehouse,
    )

    assert code == 0
    assert warehouse.datasets == {"p.d": "europe-west1"}
    assert {r["month"][:7] for r in warehouse.tables["p.d.t"].rows} == {"2026-10", "2026-11"}


def test_bigquery_export_needs_a_project_and_a_dataset(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("PRIORITIZER_BIGQUERY_PROJECT", raising=False)
    monkeypatch.delenv("PRIORITIZER_BIGQUERY_DATASET", raising=False)

    with pytest.raises(SystemExit):
        _load().main(["--to-bigquery"], warehouse=FakeWarehouse())
    assert "--project" in capsys.readouterr().err


def test_out_and_to_bigquery_are_exclusive(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        _load().main(["--to-bigquery", "--out", str(tmp_path / "x.json")])


def _key(row: Any) -> tuple[str, str]:
    return (str(row.month), row.chw_id)


def await_read(reader: Any, site: str, months: Any) -> list[Any]:
    return asyncio.run(reader.read("c10_site_uuid", site, months))


def test_without_the_bigquery_extra_it_says_how_to_install_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seed = _load()

    def missing(project: str) -> Any:
        raise ImportError("google.cloud")

    monkeypatch.setattr(seed, "GoogleBigQueryWarehouse", missing)

    with pytest.raises(SystemExit):
        seed.main(["--to-bigquery", "--project", "p", "--dataset", "d"])
    assert ".[bigquery]" in capsys.readouterr().err


def test_a_table_with_another_schema_fails_without_loading(
    capsys: pytest.CaptureFixture[str],
) -> None:
    warehouse = FakeWarehouse()
    warehouse.ensure_dataset("p.d", location="EU")
    warehouse.ensure_table("p.d.t", [], partition_field="month", clustering=())

    code = _load().main(
        ["--to-bigquery", "--project", "p", "--dataset", "d", "--table", "t"], warehouse=warehouse
    )

    assert code == 1
    assert warehouse.tables["p.d.t"].rows == []
    assert "another schema" in capsys.readouterr().err
