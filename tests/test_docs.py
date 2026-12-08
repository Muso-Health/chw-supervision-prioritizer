from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]


def test_the_backlog_has_its_columns_and_the_open_decisions() -> None:
    sheet = load_workbook(ROOT / "docs/backlog.xlsx").active
    rows = list(sheet.iter_rows(values_only=True))

    assert rows[0] == ("id", "phase", "task", "priority", "status")
    assert {r[4] for r in rows[1:]} == {"done", "pending"}
    pending = {str(r[2]).lower() for r in rows[1:] if r[4] == "pending"}
    for task in (
        "define weights with clinical/meal",
        "choose predictor by backtest",
        "decide peer_pool level",
        "config editing ui in the catalog",
    ):
        assert task in pending


def test_the_design_doc_covers_its_sections() -> None:
    text = (ROOT / "docs/design/prioritizer-design.md").read_text()
    for heading in (
        "Score model",
        "Data model",
        "chw_priority_inputs",
        "Config governance",
        "own_instructions",
        "indicator_id",
        "Catalog integration",
        "Output contract",
        "Defaults",
    ):
        assert heading in text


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
