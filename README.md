# chw-supervision-prioritizer

Stateless service that ranks community health workers (CHWs) by predicted supervision
priority. It reads monthly inputs (BigQuery `chw_priority_inputs`, or a synthetic fake),
loads its scoring config (the catalog AI system's signed `own_instructions`, or
`config.example.json`), and returns an explainable JSON ranking.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
python scripts/gate.py full
uvicorn main:app --app-dir src --reload
```

Architecture rules: `CLAUDE.md`. Design: `docs/design/prioritizer-design.md`.
