import importlib.util
import json
from pathlib import Path
from types import ModuleType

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
