# chw-supervision-prioritizer

Stateless service that ranks community health workers (CHWs) by predicted supervision
priority. It reads monthly inputs (BigQuery `chw_priority_inputs`, or a synthetic fake),
loads its scoring config (the catalog AI system's signed `own_instructions`, or
`config.example.json`), and returns an explainable JSON ranking.

## Local setup

Needs Python 3.12. From the repo root:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m ensurepip --upgrade || python -m pip install --upgrade pip
python -m pip install --upgrade pip
pip install -e ".[dev]"            # add ",bigquery" to read the real BigQuery table
python scripts/gate.py full        # ruff, ruff format, mypy strict, whole test suite
uvicorn main:app --app-dir src --reload
```

The defaults need no external service: config from `config.example.json`, synthetic inputs.
Try it:

```bash
curl -s localhost:8000/health
curl -s localhost:8000/v1/prioritize -H 'Content-Type: application/json' \
  -d '{"pool_id": "<a c10_site_uuid>", "month": "2026-11"}'
python scripts/seed_fake_inputs.py --out fake_inputs.json   # see the synthetic rows
```

`.venv/` is git-ignored; never commit it.

### When `python3.12 -m venv` fails on `ensurepip`

On Debian/Ubuntu with the deadsnakes Python 3.12, `ensurepip` ships in a separate package.
`python3.12 -m venv .venv` then fails with "returned non-zero exit status 1" and
`python3.12 -m ensurepip` reports "No module named ensurepip". Fix it either way:

1. With sudo (preferred): `sudo apt install python3.12-venv`, delete the half-made `.venv`,
   and run the sequence above unchanged.
2. Without sudo: create the venv without pip and seed pip into it from any other pip ≥ 22.3
   (for example a system or conda `pip`), which supports `--python`:

   ```bash
   python3.12 -m venv --without-pip .venv
   pip --python .venv/bin/python install --upgrade pip
   . .venv/bin/activate
   pip install -e ".[dev]"
   python scripts/gate.py full
   ```

Architecture rules: `CLAUDE.md`. Design: `docs/design/prioritizer-design.md`.
