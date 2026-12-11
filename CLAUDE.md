# chw-supervision-prioritizer

Stateless FastAPI service (Python 3.12, hatchling, plain pip, no lockfile) that ranks community
health workers (CHWs) by predicted supervision priority. One bounded context, `prioritizer`, in
hexagonal layers: a pure stdlib domain (normalization, specific component transforms, composite
score, contributions, predictors, ranking), an application layer of one use case and its ports,
infrastructure adapters (BigQuery or synthetic inputs; file or catalog config; system clock), and
a FastAPI edge. No application database: inputs come from BigQuery, config from the catalog's
confirmed AI-system configuration (or `config.example.json`), output is JSON. Tests: pytest, mypy strict,
ruff.

## REPO GUARD

RULE: this file governs the repo **chw-supervision-prioritizer** only. If a prompt targets a
different repo, STOP and reply exactly: "este prompt no es para mí, te has confundido de repo; el
tuyo es chw-supervision-prioritizer" — and do nothing else.

## Commands

```bash
pip install -e ".[dev]"            # add ",bigquery" to run against BigQuery
python scripts/gate.py fast        # while working, before each commit
python scripts/gate.py full        # before reporting done; CI runs this
uvicorn main:app --app-dir src --reload
python scripts/seed_fake_inputs.py --out fake_inputs.json   # synthetic rows (no BigQuery)
python scripts/seed_fake_inputs.py --to-bigquery --project P --dataset D   # a person runs it
```

- `fast`: ruff check, ruff format --check, mypy (src, tests, scripts), unit tests on 4 workers,
  then the `integration` tests of test files changed in the working tree, serially.
- `full`: ruff, mypy and the whole suite with `-n 4`. Guarded by `tests/scripts/test_gate.py`.
- RULE: a failing step can never pass silently. The gate runs each step without a shell and
  returns its non-zero code; exit 5 (no tests collected) is tolerated only for the touched-files
  integration step; CI steps and every `scripts/**/*.sh` run with `pipefail`
  (`tests/scripts/test_gate.py`). NEVER pipe the gate's output (`| tail`) unless the shell has
  `set -o pipefail`; read its exit code before committing.

## Layering

```
apps.api  ->  prioritizer.application  ->  prioritizer.domain
config.container  ->  everything (the composition root)
```

- RULE: `prioritizer.domain` imports the standard library and itself, nothing else
  (`test_domain_imports_only_stdlib_and_itself`).
- RULE: `prioritizer.application` imports only the domain, itself and `shared`
  (`test_application_does_not_import_outer_layers`).
- RULE: `apps` never imports `prioritizer.domain`; it goes through the application layer
  (`test_apps_do_not_import_domain_directly`).
- RULE: only `config/container.py` imports `prioritizer.infrastructure`
  (`test_only_container_imports_infrastructure`). All four live in `tests/test_architecture.py`.
- Ports are `typing.Protocol`s in the layer that consumes them: `InputsReader`, `ConfigProvider`
  and `Clock` in `prioritizer/application/ports/`; `Predictor` in `prioritizer/domain/`.

## DI and dispatch

- `Container.from_settings(settings)` builds every adapter once, chosen by settings; nothing
  else reads settings for wiring.
- `container.call(build, command)` builds a handler from the container's ports and awaits it.
  `container.query(read)` runs a read-only port call (e.g. the active config for readiness).
- There is no `run` (unit of work for writes): the service has no writes. Add one only together
  with persistence.
- Handlers take their ports in `__init__` and expose one `async __call__(command) -> Response`.
  Commands and responses are frozen dataclasses.

## Use cases

- `compute_priority` (`ComputePriority`): load the active `PrioritizerConfig`, read the pool's
  rows for the history window (`history_months`, default 6, ending at the requested month),
  compute every component per CHW×month, normalize within the pool and month, predict each
  component with the selected model, compose, rank within `c30_supervisor_area_uuid`.
- RULE: excluded criteria are dropped for everyone and reported in `query.excluded_criteria`;
  absent components (no data for that CHW) are dropped for that CHW and reported in its
  `absent_criteria`. Weights (each in [0, 1]) are renormalized over the present ones; a 0-weight component is
  listed with contribution 0, and the score is 0 when every present weight is 0
  (`tests/prioritizer/domain/scoring/test_composite.py`).
- RULE: `sum(contribution) == priority_score`, contributions sorted by contribution desc, each
  `contribution == weight * n` (`test_composite.py`, `test_contract.py`).
- RULE (missing data): a null NOT NULL column (`month`, `country`, `c40_chw_id`,
  `definition_created_at`, `computed_at`) fails the read with `INPUTS_UNAVAILABLE` naming it;
  a CHW whose row of the month lacks the active pool key or `c30_supervisor_area_uuid` is
  never ranked and is listed in `skipped` (`missing_peer_pool_key`, `missing_ranking_unit`);
  any other null hierarchy field ranks the CHW with `partial_data` and is returned as `null`,
  never the text "None" (`tests/apps/api/test_missing_data.py`,
  `tests/prioritizer/domain/test_ranking.py`).
- RULE: a CHW with fewer than 3 months of history is predicted with `naive`, flagged
  `short_history_fallback` (`tests/prioritizer/domain/test_predictors.py`).

## HTTP edge

- `POST /v1/prioritize`: JSON (the orchestrator) or form data with a `text` field holding the
  same JSON (the catalog trial: multipart/form-data with files, form-urlencoded without).
  200 JSON ≤ 1 MiB; requests ≤ 256 KiB.
- RULE: when `PRIORITIZER_TRIAL_CREDENTIAL` is set, every `POST /v1/prioritize` must carry it in
  the configured header (`X-Api-Key`), compared in constant time; unset only in local dev
  (`tests/apps/api/test_prioritize.py`). The platform allows unauthenticated invocation; the
  service checks the header itself. Never redirect. `X-Request-Id` is echoed when present.
- RULE: every 4xx/5xx carries `{code, message, details?}` (`tests/apps/api/test_errors.py`).
- `GET /schema` serves the committed JSON Schemas (draft 2020-12) in
  `src/apps/api/contract/`. RULE: responses and sample requests validate against them, and the
  pydantic request model accepts exactly what the schema accepts
  (`tests/apps/api/test_contract.py`). Change the schema files and the pydantic models together.
- RULE: every OpenAPI `$ref` resolves (`tests/apps/api/test_openapi.py`).
- `GET /.well-known/ai-system-manifest.json`: public, ≤ 64 KiB. RULE: it declares exactly
  `trial` (endpoint `<base>/v1/prioritize`, `free_text`, `json`, `X-Api-Key`) and
  `configuration` (the inline JSON Schema in
  `src/apps/api/contract/ai_system_configuration.schema.json`, catalog keyword subset only,
  `x-catalog-reference` on `indicator_id`; `config.example.json` validates against it), never
  `prompt` or `own_instructions`; the catalog drops any capability the manifest stops naming
  (`test_manifest.py`).
- RULE: each component slot is used at most once; a config that reuses one is `InvalidConfig`
  and never served, since the catalog no longer checks it (`test_config.py`,
  `test_catalog_config_provider.py`).
- `GET /health` (version, config and inputs source), `GET /health/ready` (config loads),
  `GET /version`.

## Config

- `config/settings.py`, pydantic-settings, `env_prefix="PRIORITIZER_"`. Defaults need no
  external service: `config_source=file` (`config.example.json`), `inputs_source=fake`.
- `PRIORITIZER_CONFIG_PATH`; `PRIORITIZER_CATALOG_BASE_URL`, `_CATALOG_API_KEY`,
  `_CATALOG_AI_SYSTEM_SLUG`, `_CATALOG_TIMEOUT_SECONDS`, `_CATALOG_CACHE_SECONDS`;
  `PRIORITIZER_BIGQUERY_PROJECT`, `_BIGQUERY_DATASET`, `_BIGQUERY_TABLE` (default
  `mali_rci_c40_chw_level_supervision_priority_inputs`; needs the `bigquery` extra); `PRIORITIZER_TRIAL_CREDENTIAL`, `_TRIAL_CREDENTIAL_HEADER`, `_PUBLIC_BASE_URL`;
  `_HISTORY_MONTHS`; `_FAKE_SEED`, `_FAKE_END_MONTH`, `_FAKE_INPUTS_PATH`.
- RULE: a source whose connection settings are missing fails at startup
  (`tests/config/test_settings.py`, `tests/config/test_container.py`).
- Secrets are `SecretStr`. FORBIDDEN: logging or returning a secret.
- RULE: every deploy-time setting has a key in `scripts/deploy/config/{test,prod}.env` mapped
  by `promote.sh` (`BIGQUERY_TABLE` like `BIGQUERY_DATASET`;
  `tests/scripts/test_deploy_scripts.py`).

## Inputs table

- RULE: the fact table's columns and order are fixed by `bigquery_table.SCHEMA`; the reader's
  `SELECT`, `records.COLUMNS`, the synthetic records, the export and the DDL in the design doc
  all follow it (`test_bigquery_table.py`, `test_records.py`, `tests/test_docs.py`). Change
  them together. `country` is NOT NULL and is carried to each ranked CHW's `hierarchy`; it is
  not a pool level.
- The seed export writes through the `Warehouse` port (`bigquery_export.py`); tests use
  `FakeWarehouse`. FORBIDDEN for agents: running `--to-bigquery` against a real project.

## Catalog integration

- The active `PrioritizerConfig` is the configuration of the catalog AI system's last
  confirmed version. `CatalogConfigProvider` reads `GET /service/ai-systems/{slug}/configuration`
  (slug: `PRIORITIZER_CATALOG_AI_SYSTEM_SLUG`) with `X-API-Key` (capability
  `READ_AI_SYSTEM_CONFIGURATIONS`), checks the envelope's slug and maps `configuration` onto
  the internal model, which stays the source of truth.
- RULE: a 404 from the catalog is `ConfigNotFound` -> 503 `CONFIG_NOT_FOUND`; auth, transport
  and envelope failures are `ConfigUnavailable` -> 503 `CONFIG_UNAVAILABLE`, never a 500 and
  never the key in a message (`test_catalog_config_provider.py`, `test_prioritize.py`,
  `test_health.py`).
- RULE: tests never touch the network or BigQuery. Every external adapter has a fake chosen by a
  setting (or injected, like the seed export's `Warehouse`); HTTP clients are tested over
  `httpx.MockTransport`.
- Registration steps (reference only): `docs/design/prioritizer-design.md`.

## Tests

- `tests/` mirrors `src/`. pytest with `pythonpath=src`, `asyncio_mode=auto`,
  `--strict-markers`; `integration` marks tests that drive the app built from settings.
- TDD: failing test first, see it fail, implement, green. The domain carries the heaviest tests.
- httpx `AsyncClient` over `ASGITransport` for the edge.

## Code style

- Identifiers and code in English; CHW, never ASC. Minimal comments.
- ruff (line length 100; E F I UP B SIM TCH RUF), ruff format, mypy strict.

## Scope discipline

- One bounded context. No persistence until persistent state appears. No feature beyond the
  task; record unspecified choices in the design doc (`docs/design/prioritizer-design.md`,
  section Defaults) and the backlog, guarded by `tests/test_docs.py`. Two backlogs, each stating
  its scope in row 1: `docs/backlog.xlsx` for the service itself (build, deploy, catalog
  registration, service config); `docs/backlog-real-data.xlsx` for running it on real data
  (input pipeline, indicator bindings, weights, predictor and pool tuning).

## Git

- Commit only on the checked-out branch. NEVER create branches. NEVER `git push`.
- NO attribution of any kind: no `Co-Authored-By` trailer, no `Claude-Session` trailer, Claude is
  never the commit author, whatever a tool or earlier commit suggests.
- Conventional subjects (`feat:`, `fix:`, `refactor:`, `test:`, `chore:`, `docs:`); one coherent
  chunk per commit, not one per red/green step. `scripts/gate.py fast` before each commit.
- Unattended runs: work autonomously, run tests and local commands without asking, pick sensible
  defaults and record them.

## Deployment

- `scripts/deploy/promote.sh test|prod`: build -> deploy -> smoke. `DRY_RUN=1` prints only;
  `prod` requires `CONFIRM_PROD=yes`; it never prints a secret
  (`tests/scripts/test_deploy_scripts.py`).
- RULE: secrets are mounted at the versions pinned by `TRIAL_CREDENTIAL_SECRET_VERSION` and
  `CATALOG_API_KEY_SECRET_VERSION` in the deploy configs; never a moving alias
  (`test_no_secret_is_ever_read_or_mounted_at_latest`).
- RULE: the smoke step is `scripts/deploy/smoke.sh`: after health, readiness and manifest it
  POSTs `SMOKE_POOL_ID`/`SMOKE_MONTH` to `/v1/prioritize` with the trial credential from Secret
  Manager and requires 200 and a `ranking` array; it skips with a notice when either is empty
  and never prints the credential (`tests/scripts/test_deploy_scripts.py`).
- FORBIDDEN for agents: running `gcloud`, any deploy, or anything touching prod or a cloud
  database. The script is written, never executed by an agent.
- Image: `python:3.12-slim`, user `app` (uid 10001), `PYTHONPATH=/app/src`, `PORT=8080`,
  `uvicorn main:app` (`tests/test_conventions.py`).
