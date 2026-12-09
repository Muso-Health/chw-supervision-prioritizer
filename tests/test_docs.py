from pathlib import Path

import pytest
from openpyxl import load_workbook

from prioritizer.infrastructure.inputs.bigquery_table import create_table_ddl

ROOT = Path(__file__).resolve().parents[1]


SERVICE_BACKLOG = "docs/backlog.xlsx"
DATA_BACKLOG = "docs/backlog-real-data.xlsx"
HEADER = ("id", "phase", "task", "priority", "status")
MOVED = {
    "P8-01": "high",
    "P6-04": "medium",
    "P6-01": "high",
    "P6-02": "high",
    "P6-03": "high",
    "P6-06": "medium",
}


def sheet_rows(name: str) -> list[tuple[object, ...]]:
    return list(load_workbook(ROOT / name).active.iter_rows(values_only=True))


def items(*names: str) -> list[tuple[object, ...]]:
    """Backlog items (below the scope line and the header) of the given files, both by default."""
    files = names or (SERVICE_BACKLOG, DATA_BACKLOG)
    return [row for name in files for row in sheet_rows(name)[2:]]


@pytest.mark.parametrize(
    ("name", "scope"),
    [(SERVICE_BACKLOG, "the prioritizer service itself"), (DATA_BACKLOG, "on real data")],
)
def test_each_backlog_states_its_scope_then_its_columns(name: str, scope: str) -> None:
    rows = sheet_rows(name)

    assert scope in str(rows[0][0]).lower()
    assert all(cell is None for cell in rows[0][1:])
    assert rows[1] == HEADER
    assert {r[4] for r in rows[2:]} <= {"done", "pending"}
    assert all(r[0] and r[2] and r[3] in {"high", "medium", "low"} for r in rows[2:])


def test_the_real_data_items_moved_with_their_priority() -> None:
    data = {r[0]: r for r in items(DATA_BACKLOG)}
    service = {r[0] for r in items(SERVICE_BACKLOG)}

    for item_id, priority in MOVED.items():
        assert item_id not in service
        assert data[item_id][3] == priority
        assert data[item_id][4] == "pending"
    assert set(data) == set(MOVED)


def test_the_backlogs_hold_the_open_decisions() -> None:
    pending = {str(r[2]).lower() for r in items() if r[4] == "pending"}
    for task in (
        "define weights with clinical/meal",
        "choose predictor by backtest",
        "decide peer_pool level",
        "config editing ui in the catalog",
    ):
        assert task in pending


def test_claude_md_says_where_each_kind_of_item_goes() -> None:
    claude = (ROOT / "CLAUDE.md").read_text()
    assert SERVICE_BACKLOG in claude
    assert DATA_BACKLOG in claude


def test_the_design_doc_covers_its_sections() -> None:
    text = (ROOT / "docs/design/prioritizer-design.md").read_text()
    for heading in (
        "Score model",
        "Data model",
        "mali_rci_c40_chw_level_supervision_priority_inputs",
        "PRIORITIZER_BIGQUERY_TABLE",
        "country",
        "Config governance",
        "signed `configuration` field",
        "indicator_id",
        "Catalog integration",
        "Output contract",
        "Defaults",
    ):
        assert heading in text
    assert "own_instructions" not in text


def test_the_readme_documents_a_standard_local_setup() -> None:
    text = (ROOT / "README.md").read_text()
    for step in (
        "python3.12 -m venv .venv",
        "python -m ensurepip --upgrade",
        "python -m pip install --upgrade pip",
        'pip install -e ".[dev]"',
        "python scripts/gate.py full",
        "uvicorn main:app --app-dir src",
        "python3.12-venv",
    ):
        assert step in text
    assert "data-catalog-engine" not in text


def test_the_readme_documents_the_bigquery_seed_export() -> None:
    text = (ROOT / "README.md").read_text()
    assert "python scripts/seed_fake_inputs.py --to-bigquery" in text
    assert 'pip install -e ".[dev,bigquery]"' in text


def test_the_design_doc_documents_the_exact_table_ddl() -> None:
    text = (ROOT / "docs/design/prioritizer-design.md").read_text()
    table = "<project>.<dataset>.mali_rci_c40_chw_level_supervision_priority_inputs"
    assert f"```sql\n{create_table_ddl(table)}```" in text


def test_the_backlog_records_country_the_table_name_and_the_export() -> None:
    rows = items()
    done = " | ".join(str(r[2]).lower() for r in rows if r[4] == "done")
    pending = " | ".join(str(r[2]).lower() for r in rows if r[4] == "pending")

    assert "country" in done
    assert "prioritizer_bigquery_table" in done
    assert "--to-bigquery" in done
    assert "mali_rci_c40_chw_level_supervision_priority_inputs" in pending
    assert "country as a peer_pool level" in pending


def test_the_missing_data_policy_is_documented_and_its_decision_closed() -> None:
    design = (ROOT / "docs/design/prioritizer-design.md").read_text()
    for term in ("Missing data", "skipped", "missing_peer_pool_key", "missing_ranking_unit"):
        assert term in design
    assert "Policy for rows missing a pool or ranking level" not in design

    rows = items()
    [policy] = [r for r in rows if "rows missing a pool or ranking level" in str(r[2]).lower()]
    assert policy[4] == "done"

    claude = (ROOT / "CLAUDE.md").read_text()
    assert "tests/apps/api/test_missing_data.py" in claude


def test_the_smoke_check_of_the_real_reader_is_documented() -> None:
    design = (ROOT / "docs/design/prioritizer-design.md").read_text()
    for term in ("scripts/deploy/smoke.sh", "SMOKE_POOL_ID", "SMOKE_MONTH", "real inputs reader"):
        assert term in design
    assert "scripts/deploy/smoke.sh" in (ROOT / "CLAUDE.md").read_text()

    rows = items()
    [smoke] = [r for r in rows if "smoke verifies the real reader" in str(r[2]).lower()]
    assert smoke[4] == "done"
    [values] = [r for r in rows if "set smoke_pool_id and smoke_month" in str(r[2]).lower()]
    assert values[4] == "pending"


def test_pinned_secret_versions_are_documented() -> None:
    design = (ROOT / "docs/design/prioritizer-design.md").read_text()
    for term in ("TRIAL_CREDENTIAL_SECRET_VERSION", "CATALOG_API_KEY_SECRET_VERSION"):
        assert term in design
    assert ":latest" not in design
    assert "CATALOG_API_KEY_SECRET_VERSION" in (ROOT / "CLAUDE.md").read_text()

    rows = items()
    [pinned] = [r for r in rows if "pin deploy secret versions" in str(r[2]).lower()]
    assert pinned[4] == "done"


def test_the_catalog_configuration_read_is_documented_and_tracked() -> None:
    design = (ROOT / "docs/design/prioritizer-design.md").read_text()
    for term in (
        "GET /service/ai-systems/{slug}/configuration",
        "READ_AI_SYSTEM_CONFIGURATIONS",
        "CONFIG_NOT_FOUND",
        "PRIORITIZER_CATALOG_AI_SYSTEM_SLUG",
    ):
        assert term in design
    assert "/versions/{version}" not in design
    assert "/configuration" in (ROOT / "CLAUDE.md").read_text()

    rows = {r[0]: r for r in items(SERVICE_BACKLOG)}
    assert "/configuration" in str(rows["P9-07"][2])
    assert rows["P9-07"][4] == "done"
    assert "test" in str(rows["P9-10"][2]).lower()
    assert rows["P9-10"][4] == "done"
    switch_task = "switch prod config_source to catalog"
    [switch] = [r for r in rows.values() if switch_task in str(r[2]).lower()]
    assert switch[4] == "pending"
    design = (ROOT / "docs/design/prioritizer-design.md").read_text()
    [row] = [line for line in design.splitlines() if line.startswith("| Deployed config source")]
    assert "test: `catalog`" in row
    assert "prod: `file`" in row


def test_the_example_config_uses_indicator_slugs() -> None:
    import json
    import re

    config = json.loads((ROOT / "config.example.json").read_text())
    for component in config["components"]:
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", component["indicator_id"])
