# CHW supervision prioritizer — design

## 1. Purpose and scope

Supervisors cannot visit every community health worker (CHW) every month. The prioritizer
ranks the CHWs of a peer pool by **predicted supervision priority** for the next supervision
round, and explains each position with per-criterion contributions.

It is one bounded context, `prioritizer`, deployed as a **stateless** HTTP service:

- inputs: the monthly fact table `mali_rci_c40_chw_level_supervision_priority_inputs`
  (BigQuery; the name is a setting);
- config: the scoring model, governed in the data catalog as the AI system's signed
  configuration, read from `/service/ai-systems/{slug}/configuration` (a local
  `config.example.json` is the fallback for development);
- output: a JSON ranking, synchronously, per request.

**Persistence.** There is no application database. Nothing the service computes has to
outlive the request: inputs and config have their own systems of record. Add persistence only
if persistent state appears (e.g. storing issued rankings for audit, or supervisor feedback on
them), and then with its own design.

## 2. Data model

### 2.1 `mali_rci_c40_chw_level_supervision_priority_inputs`

Grain: **one row per month × CHW** (`c40`), for every country the programme covers (Mali and
Côte d'Ivoire). The table name is configurable: `PRIORITIZER_BIGQUERY_TABLE` (default
`mali_rci_c40_chw_level_supervision_priority_inputs`), next to `PRIORITIZER_BIGQUERY_PROJECT`
and `PRIORITIZER_BIGQUERY_DATASET`; the deploy configs carry it as `BIGQUERY_TABLE`. The
reader queries `project.dataset.table` built from those three settings.

Columns, in this exact order (the reader's `SELECT`, the synthetic records and the BigQuery
export all follow it):

| Column | Type | Meaning |
| --- | --- | --- |
| `month` | `DATE NOT NULL` | first day of the month |
| `c40_chw_area_uuid`, `c40_chw_area_name` | `STRING` | the CHW's catchment area |
| `cscom_area` | `STRING` | community health centre area |
| `c40_chw_id` | `STRING NOT NULL` | the CHW |
| `c40_chw_name` | `STRING` | the CHW's name |
| `c30_supervisor_area_uuid`, `c30_supervisor_area_name` | `STRING` | supervision area — the **ranking unit** |
| `c30_supervisor_uuid`, `c30_supervisor_name` | `STRING` | the supervisor |
| `c20_health_area_uuid`, `c20_health_area_name` | `STRING` | health area |
| `c10_site_uuid`, `c10_site_name` | `STRING` | site — the default **peer pool** |
| `country` | `STRING NOT NULL` | country of the CHW, lower case: `mali`, `rci` |
| `definition_created_at` | `TIMESTAMP NOT NULL` | when the slot definitions in force were created |
| `i1` … `i16` | `FLOAT64` | the CHW's indicator values for the month |
| `computed_at` | `TIMESTAMP NOT NULL` | when the row was computed |

```sql
CREATE TABLE IF NOT EXISTS `<project>.<dataset>.mali_rci_c40_chw_level_supervision_priority_inputs` (
  month DATE NOT NULL,
  c40_chw_area_uuid STRING,
  c40_chw_area_name STRING,
  cscom_area STRING,
  c40_chw_id STRING NOT NULL,
  c40_chw_name STRING,
  c30_supervisor_area_uuid STRING,
  c30_supervisor_area_name STRING,
  c30_supervisor_uuid STRING,
  c30_supervisor_name STRING,
  c20_health_area_uuid STRING,
  c20_health_area_name STRING,
  c10_site_uuid STRING,
  c10_site_name STRING,
  country STRING NOT NULL,
  definition_created_at TIMESTAMP NOT NULL,
  i1 FLOAT64,
  i2 FLOAT64,
  i3 FLOAT64,
  i4 FLOAT64,
  i5 FLOAT64,
  i6 FLOAT64,
  i7 FLOAT64,
  i8 FLOAT64,
  i9 FLOAT64,
  i10 FLOAT64,
  i11 FLOAT64,
  i12 FLOAT64,
  i13 FLOAT64,
  i14 FLOAT64,
  i15 FLOAT64,
  i16 FLOAT64,
  computed_at TIMESTAMP NOT NULL
)
PARTITION BY month
CLUSTER BY country, c10_site_uuid, c30_supervisor_area_uuid, c40_chw_id;
```

Partitioning by `month` keeps a request's history window to a few partitions; clustering
follows the hierarchy a request filters on, coarsest first.

If a month is recomputed, the row with the latest `computed_at` wins. The reader returns every
row in the window of the CHWs that have at least one row in the pool, so a CHW whose month lacks
the pool key still reaches the ranking, to be reported as skipped (2.3).

`country` is carried through the stack — read, generated, and returned in each ranked CHW's
`hierarchy` — but it is not yet a `peer_pool_level`; it can become one without a schema change.

### 2.2 Slots and indicators

`i1..i16` are **slots**: positional columns whose meaning comes from the config, never from the
service. Each config component names its `slot` and the catalog `indicator_id` that fills it.
That keeps the table schema fixed while the governed config decides what a slot is.

The example config binds:

| Slot | Indicator (example id) | Criterion | Transform |
| --- | --- | --- | --- |
| i1 | chw-household-visit-coverage | household_coverage | identity, lower is need |
| i2 | chw-task-timeliness | task_timeliness | identity, lower is need |
| i3 | chw-under5-assessments | under5_activity | identity, lower is need |
| i4 | chw-pregnancy-follow-up | pregnancy_follow_up | identity, lower is need |
| i5 (+ i6) | chw-reaccreditation-exam | reaccreditation | reaccreditation (i6 = months since exam) |
| i7 | chw-objective-evaluation | objective_evaluation | objective (score out of 20) |
| i8 (+ i9) | chw-community-feedback-negativity | community_feedback | feedback (i8 = Σ conf·neg, i9 = Σ conf) |
| i10 | chw-referral-completion | referral_completion | identity, lower is need |
| i11 | chw-stock-out-days | stock_outs | identity, higher is need |
| i12 | chw-data-quality-errors | data_quality | identity, higher is need |

`i13..i16` are unbound in the example.

### 2.3 Missing data

What a missing value does depends on what it breaks:

| Missing in a row | Effect | Why |
| --- | --- | --- |
| a `NOT NULL` column: `month`, `country`, `c40_chw_id`, `definition_created_at`, `computed_at` | the whole read fails: `INPUTS_UNAVAILABLE` (503), naming the column | data-integrity / pipeline error |
| the key of the active `peer_pool_level` (`c10_site_uuid`, `c20_health_area_uuid` or `c30_supervisor_area_uuid`), in the row of `month` | the CHW is **skipped**: not ranked, listed in `skipped` as `missing_peer_pool_key` | it cannot be placed in the pool |
| `c30_supervisor_area_uuid` (the ranking unit), in the row of `month` | the CHW is **skipped** as `missing_ranking_unit` | it has no ranking unit |
| any other hierarchy field: names, `c40_chw_area_*`, `cscom_area`, `c30_supervisor_uuid`, a non-pool `c10`/`c20` id | the CHW is ranked, flagged `partial_data`; nulls are returned as `null` | the score does not depend on them |
| an indicator slot `i1..i16` | the component is absent for that CHW (3.3); all active components absent: `no_data` | unchanged |

- A missing pool key is reported before a missing ranking unit.
- A row of a history month without the pool key is left out of that CHW's history and of the
  month's normalization. A row with another pool key (a CHW that moved) is ignored.
- A skipped CHW whose row has the pool key (only its ranking unit is missing) still counts as a
  peer when the pool is normalized; it is only left out of the ranking.
- `chw_ids` filters `skipped` like it filters `ranking`. A pool whose CHWs of the month are all
  skipped answers 200 with an empty `ranking`; a pool with no CHW in the month is
  `POOL_NOT_FOUND`.

## 3. Score model

For a pool `P` (the CHWs whose `peer_pool_level` column equals the requested `pool_id`) and a
month `m`, every component `i` yields a need value `n_i ∈ [0, 1]` per CHW, higher meaning more
need of supervision.

### 3.1 Raw value (transform)

- **identity**: the slot value.
- **reaccreditation**: from the exam score `s` (slot) and months since the exam `t`
  (`months_since_slot`), with pass threshold `T`, scale `[min, max]`, gap `[g_lo, g_hi]` and
  half-life `H`:
  - severity, piecewise with a gap:
    - fail (`s < T`): `g_hi + (1 − g_hi) · (T − s) / (T − min)` ∈ `[g_hi, 1]`;
    - pass (`s ≥ T`): `g_lo · (max − s) / (max − T)` ∈ `[0, g_lo]`;
    - `s` is clamped to `[min, max]`; nothing lands inside `(g_lo, g_hi)`.
  - decay: `0.5^(t / H)`.
  - `n = severity · decay`. No score or no exam date: the component is absent.
- **objective**: `g = score / max` (clamped to `[0, 1]`); a missing month counts as `0`;
  `g_avg_3m` averages the months that exist among `m`, `m−1`, `m−2`;
  `n = 1 − (0.7 · g_month + 0.3 · g_avg_3m)`.
- **feedback**: confidence-weighted negativity of on-topic community comments, smoothed toward a
  prior `p0` with strength `α`:
  `x = (Σ conf·neg + α · p0) / (Σ conf + α)`. Zero on-topic comments (`Σ conf = 0`): absent.
  `p0` is the config's `prior`, or else the pool's pooled rate for the month
  (`Σ_P Σ conf·neg / Σ_P Σ conf`, 0.5 when the pool has no comments).

### 3.2 Normalization

Per component, per month, among the CHWs of the pool that have a raw value:

- **percentile**: mid-rank percentile, `(less + 0.5 · (equal − 1)) / (N − 1)`: lowest 0,
  highest 1, ties share their average rank; a pool of one, or without spread, is neutral (0.5).
- **direct**: the value as is, clamped to `[0, 1]`.
- `direction`: `higher_is_need` (default) or `lower_is_need` (then `n = 1 − n`).

### 3.3 Composite score and contributions

Over the **active** components (configured, not excluded by the request) that are **present**
for the CHW:

```
w_i'  = w_i / Σ_present w_j          (renormalized; Σ w_i' = 1)
score = Σ_present w_i' · n_i
contribution_i = w_i' · n_i          (Σ contribution_i = score)
```

- **excluded** criteria (request): dropped for every CHW, echoed in `query.excluded_criteria`.
- **absent** criteria (no data for that CHW): dropped for that CHW, listed in its
  `absent_criteria`, flag `partial_data`; nothing present: score 0, flag `no_data`.
- `partial_data` is also set when the CHW's hierarchy has a null name or non-key id (2.3).
- Contributions are sorted by contribution, descending (ties by criterion).

### 3.4 Prediction

The ranking predicts the priority of the next round from the history window (6 months ending at
`month`). Each component's normalized history is forecast with the selected model, then
composed; with linear models and fixed weights this equals forecasting the composite score,
while keeping every contribution `w_i' · n̂_i` additive and explainable.

- **naive**: `ŝ = s_last` (the score of `month`).
- **ewma** (`λ`, default 0.5): `S_t = λ · x_t + (1 − λ) · S_{t−1}`.
- **holt** (`α` 0.5, `β` 0.3 by default): level + trend, one step ahead.
- A CHW with **fewer than 3 months** of history is predicted with naive and flagged
  `short_history_fallback`. Forecasts are clamped to `[0, 1]`.
- For ewma/holt each contribution's `breakdown` carries `observed_n`.

### 3.5 Ranking

Only CHWs with a row in `month` are ranked. Ranks restart at 1 within each ranking unit
(`c30_supervisor_area_uuid`), by priority descending, ties by `chw_id`. `chw_ids` in the request
filters the output only: normalization always uses the whole pool.

## 4. Config governance

### 4.1 `PrioritizerConfig`

```json
{
  "config_version": 1,
  "peer_pool_level": "c10_site_uuid",
  "predictor": {"model": "naive", "params": {}},
  "components": [
    {
      "slot": "i5",
      "indicator_id": "chw-reaccreditation-exam",
      "criterion": "reaccreditation",
      "weight": 1,
      "normalization": "direct",
      "params": {
        "transform": "reaccreditation",
        "months_since_slot": "i6",
        "pass_threshold": 14, "min_score": 0, "max_score": 20,
        "half_life_months": 3, "gap": [0.4, 0.6]
      }
    }
  ]
}
```

Rules: `peer_pool_level` ∈ {`c10_site_uuid`, `c20_health_area_uuid`,
`c30_supervisor_area_uuid`}; `predictor.model` ∈ {naive, ewma, holt} with parameters in
`(0, 1]`; components non-empty, `slot` ∈ i1..i16, `indicator_id` and `criterion` non-empty,
criteria unique, each `slot` used by at most one component, `weight` ∈ [0, 1] (renormalized at
scoring time; a 0 weight keeps the component listed with contribution 0), `normalization` ∈ {percentile,
direct}; `params.transform` ∈ {identity, reaccreditation, objective, feedback} with its own
parameters validated. An invalid config is never used: readiness reports `CONFIG_INVALID`.
The catalog checks a published configuration only against the schema the manifest declares
(section 5); the slot-uniqueness rule is not in it, so the service enforces it itself on every
read.

### 4.2 Source of truth

The active config is the AI system definition's signed `configuration` field, as of the
catalog AI system's **last confirmed version**:

- editing the scoring model = publishing a new AI-system version carrying the new
  configuration; signing both stages confirms it; pending versions are ignored;
- each component's `indicator_id` is a catalog **indicator slug**, so the catalog knows which
  indicators feed the AI system;
- the service reads it with one call, `GET /service/ai-systems/{slug}/configuration`, sending
  the service API key in `X-API-Key`; the key needs the `READ_AI_SYSTEM_CONFIGURATIONS`
  capability. The slug is `PRIORITIZER_CATALOG_AI_SYSTEM_SLUG`. The response is an envelope
  `{slug, version, archived, configuration}`; the provider checks the slug, maps
  `configuration` field for field onto `PrioritizerConfig` (only contract fields pass; without
  `config_version` the envelope `version` is used) and validates it like any config;
- errors: 404 (`AI_SYSTEM_CONFIGURATION_NOT_FOUND`: nothing confirmed, or the confirmed
  version has no configuration) answers **503 `CONFIG_NOT_FOUND`** on `POST /v1/prioritize`
  and `/health/ready`, since the service cannot rank without a config; 401/403 (missing
  capability), other statuses, transport failures and malformed envelopes answer 503
  `CONFIG_UNAVAILABLE`; a configuration that breaks the config rules is `CONFIG_INVALID`;
- cached 60 s per instance; `config_version` is echoed in every response for traceability.

## 5. Catalog integration

The service registers as an **external AI system**:

- public HTTPS trial endpoint `POST /v1/prioritize`;
- public manifest `GET /.well-known/ai-system-manifest.json` (≤ 64 KiB):

  ```json
  {
    "manifest_version": 1,
    "capabilities": {
      "trial": {"endpoint": "https://<host>/v1/prioritize", "input": "free_text",
                "output": "json", "credential_header": "X-Api-Key"},
      "configuration": { …the configuration's JSON Schema, inline… }
    }
  }
  ```

  `capabilities.configuration` is the JSON Schema of the configuration itself
  (`$id` `urn:data-catalog:ai-system-configuration:chw-supervision-prioritizer:1`), committed in
  `src/apps/api/contract/ai_system_configuration.schema.json` and written only with the
  catalog's keyword subset; `indicator_id` carries `"x-catalog-reference": "indicator"`, so the
  catalog checks it against its indicator slugs. The catalog validates a configuration against
  it at publication.

  The catalog treats the manifest as authoritative on each pull and drops any capability it
  stops naming, so it declares the full set: `trial` and `configuration` (the signed
  `configuration` field this service reads). It declares no prompt and no own-instructions
  capability: the service governs no prompt.

- a static credential in `X-Api-Key`, checked by the service itself in constant time (the
  platform allows unauthenticated invocation).

Trial calls post a `text` field holding the same JSON request (multipart/form-data when files
are attached, form-urlencoded otherwise), carry `X-Request-Id` (echoed back) and are never
redirected.

Registration (reference only):

1. `POST /ai-systems` with the definition (purpose, input, output, limits, output review,
   components, and the version's configuration = the config JSON).
2. Sign both validation stages of the version, which confirms it.
3. `PUT /ai-systems/{slug}/manifest-url` with `https://<host>/.well-known/ai-system-manifest.json`.
4. `PUT /ai-systems/{slug}/trial-settings` with the credential header value.
5. Issue a `/service` API key with the `READ_AI_SYSTEM_CONFIGURATIONS` capability for the
   service account the prioritizer uses to read its config; store it in Secret Manager as
   `CATALOG_API_KEY_SECRET`.
6. Put the AI system's slug in `CATALOG_AI_SYSTEM_SLUG` of the deploy configs (a
   `REPLACE_WITH_…` placeholder until then: the settings and `promote.sh` refuse
   `CONFIG_SOURCE=catalog` with it) and switch `CONFIG_SOURCE` to `catalog`.

## 6. Output contract

`POST /v1/prioritize` request (JSON Schema: `GET /schema`, `input`):

```json
{"pool_id": "<value of peer_pool_level>", "month": "2026-11",
 "model": "naive|ewma|holt", "excluded_criteria": ["stock_outs"], "chw_ids": ["..."]}
```

Response (`GET /schema`, `output`), `200 application/json`, ≤ 1 MiB:

```json
{
  "query": {"month": "2026-11", "pool": {"level": "c10_site_uuid", "id": "..."},
            "model": "naive", "excluded_criteria": [], "generated_at": "...Z",
            "config_version": "1"},
  "ranking": [{
    "chw_id": "...", "chw_name": "...",
    "ranking_unit": {"level": "c30_supervisor_area_uuid", "id": "...", "name": "..."},
    "rank": 1, "priority_score": 0.71, "flags": ["partial_data"],
    "contributions": [{"criterion": "reaccreditation", "indicator_id": "...", "slot": "i5",
                       "n": 0.8, "weight": 0.1, "contribution": 0.08,
                       "breakdown": {"severity": 0.8, "decay": 1.0}}],
    "absent_criteria": ["community_feedback"],
    "hierarchy": {"country": "mali", "c10_site_uuid": "...", "c10_site_name": "...",
                  "c20_health_area_uuid": "...", "c20_health_area_name": "...",
                  "c30_supervisor_area_uuid": "...", "c30_supervisor_area_name": "...",
                  "c30_supervisor_uuid": "...", "c30_supervisor_name": "...",
                  "cscom_area": "...", "c40_chw_area_uuid": "...", "c40_chw_area_name": "..."}
  }],
  "skipped": [{"chw_id": "...", "reason": "missing_ranking_unit"}]
}
```

`ranking` holds only placeable CHWs; `skipped` lists the pool's CHWs of the month that could
not be placed, with `reason` ∈ {`missing_peer_pool_key`, `missing_ranking_unit`} (2.3). In
`hierarchy`, `c10_site_uuid` and `c20_health_area_uuid` may be `null` when they are not the
pool level; `country` and `c30_supervisor_area_uuid` never are.

Invariants: `priority_score ∈ [0, 1]`; per CHW `Σ contribution = priority_score`, contributions
sorted descending, `contribution = weight · n`, weights sum to 1 (0 when every present component weighs 0, and
then the score is 0); excluded criteria appear in
neither `contributions` nor `absent_criteria`.

Errors carry `{code, message, details?}`: `VALIDATION_FAILED` 422, `NOT_AUTHENTICATED` 401,
`UNSUPPORTED_MEDIA_TYPE` 415, `PAYLOAD_TOO_LARGE` 413 (> 256 KiB), `POOL_NOT_FOUND` 404,
`RESPONSE_TOO_LARGE` 422 (narrow with `chw_ids`), `CONFIG_UNAVAILABLE` 503, `CONFIG_INVALID`
500, `INPUTS_UNAVAILABLE` 503.

Other endpoints: `GET /health` (version, config and inputs source), `GET /health/ready`
(config loads and is valid), `GET /version`.

## 7. Runtime and deployment

- Cloud Run, image `python:3.12-slim`, non-root user (uid 10001), `PORT=8080`.
- Settings (`PRIORITIZER_*`): config source (`file` | `catalog`), inputs source (`fake` |
  `bigquery`), catalog URL / API key / slug, BigQuery project / dataset / table, trial
  credential and header, public base URL, history window.
- Secrets from Secret Manager (trial credential, catalog API key), mounted by name at a pinned
  version: `TRIAL_CREDENTIAL_SECRET_VERSION` and `CATALOG_API_KEY_SECRET_VERSION` in
  `scripts/deploy/config/{test,prod}.env` feed `--set-secrets=<VAR>=<name>:<version>`, and the
  smoke check reads the trial credential at the same version. A rotation adds a secret version,
  bumps the key and redeploys; nothing follows a moving alias.
- `scripts/deploy/promote.sh test|prod`: build → deploy → smoke; the image tag is the commit,
  so prod at a tested commit reuses its image; prod requires `CONFIRM_PROD=yes`; `DRY_RUN=1`
  prints only.
- The smoke step, `scripts/deploy/smoke.sh test|prod [URL]` (also runnable on its own), checks
  `/health`, `/health/ready` and the manifest, then POSTs `{"pool_id": SMOKE_POOL_ID, "month":
  SMOKE_MONTH}` to `/v1/prioritize` with `X-Api-Key` read from Secret Manager at smoke time. It
  requires HTTP 200 without redirect and a JSON body with a `ranking` array (possibly empty), so
  a release proves the real inputs reader and the active config answer, not only that the
  process is up. With `SMOKE_POOL_ID` or `SMOKE_MONTH` empty it prints a SKIP notice and passes.
  `DRY_RUN=1` prints every command with the credential masked.
- Without BigQuery, a deterministic synthetic generator (`scripts/seed_fake_inputs.py`) feeds
  the whole pipeline. The same script loads those rows into BigQuery
  (`--to-bigquery [--project --dataset --table --location --replace]`, defaults from the
  settings): it creates the dataset and the table (schema, partitioning and clustering of
  2.1) when missing and refuses a table with another schema. BigQuery sits behind a
  `Warehouse` port with an in-memory fake, so tests never reach the network.

## 8. Defaults

Locked for this phase:

| Decision | Default |
| --- | --- |
| Weights | equal across active components |
| Peer pool | `c10_site_uuid` |
| Predictor | naive (ewma and holt available, not default) |
| Feedback smoothing | `α = 4` |
| Reaccreditation | `H = 3` months, gap `[0.4, 0.6]` |
| Config source | `config.example.json` |

Chosen where unspecified:

| Topic | Default |
| --- | --- |
| Percentile | mid-rank; single CHW or no spread → 0.5 |
| Transforms | declared in `params.transform`; identity when omitted |
| Reaccreditation scale (example) | 0–20, pass at 14 |
| Missing reaccreditation score or exam date | component absent |
| Objective scale (example) | out of 20; no data in 3 months → n = 1 |
| Feedback prior | the pool's pooled rate of the month; 0.5 without comments |
| Month semantics | `month` = latest month of data; the ranking predicts the next round |
| History window | 6 months |
| Prediction | per component, then composed; clamped to `[0, 1]` |
| ewma / holt parameters | λ = 0.5; α = 0.5, β = 0.3 |
| Short history | < 3 months → naive, `short_history_fallback` |
| Ranked CHWs | those with a row in `month`; `chw_ids` filters output only |
| Ties | by `chw_id` |
| Credential | required on every `POST /v1/prioritize` when configured; open when unset (local only) |
| Trial body | `text` field, multipart or form-urlencoded |
| Request size | ≤ 256 KiB |
| Catalog config | last confirmed version's configuration via `/configuration`, cached 60 s |
| Archived AI system | its last confirmed configuration is still used (`archived` is not checked) |
| No confirmed configuration | 503 `CONFIG_NOT_FOUND` (typed `ConfigNotFound`, a kind of `ConfigUnavailable`) |
| Recomputed months | latest `computed_at` wins |
| Synthetic data | seed 7, ending 2026-11, 12 months, 3 sites × 2 health areas × 2 supervision areas × 5 CHWs |
| Synthetic countries | site `s` in `("mali", "rci")[(s - 1) % 2]`: sites 1 and 3 mali, site 2 rci |
| Synthetic timestamps | `definition_created_at` 2025-01-01 00:00 UTC; `computed_at` 02:00 UTC on the 1st of the next month |
| Records | every column in table order; `month` as `YYYY-MM-01`; timestamps `YYYY-MM-DD HH:MM:SS+00:00` |
| BigQuery table name | `mali_rci_c40_chw_level_supervision_priority_inputs` (`PRIORITIZER_BIGQUERY_TABLE`) |
| Partitioning | daily `PARTITION BY month` as specified (one partition per month, since `month` is the 1st) |
| Missing-data reason codes | `missing_peer_pool_key`, `missing_ranking_unit`; pool key checked first |
| Skipped CHWs as peers | counted in normalization when their row has the pool key |
| History month without the pool key | left out of the CHW's history and the month's normalization |
| Pool membership (readers) | CHWs with at least one row in the pool in the window; all their window rows are returned |
| All CHWs of the month skipped | 200 with an empty `ranking` and the `skipped` list |
| Output hierarchy | per ranked CHW, `hierarchy` with country and c10..c40 ids and names, top down |
| Seed export | appends by default (`--replace` overwrites); new dataset in `EU`; 12 months like the fake reader; seed and end month from the settings |
| Existing table with another schema | the export refuses and loads nothing |
| Smoke pool and month | test: pool `08466f80-61e9-564b-85d1-576eca0531d8` (synthetic site 1), month `2026-11` (`YYYY-MM`, as the request schema requires); prod: empty (check skipped); a non-empty environment value wins |
| Deploy project | `musohealth` for test and prod (registry `europe-west1-docker.pkg.dev/musohealth/services`, service account `chw-prioritizer-run@musohealth.iam.gserviceaccount.com`, BigQuery project); environments differ by service name |
| Deployed config source | test: `catalog` (AI system `chw-supervision-prioritizer` on the test catalog, `/service` key in secret `prioritizer-catalog-service-key`); prod: `file`, the `config.example.json` baked into the image, with placeholder slug and URL until its switch |
| Smoke request | JSON body with `pool_id` and `month` only; credential sent on curl's stdin, never on the command line |
| Smoke response check | `python3` parses the body; `ranking` must be a list |
| Secret versions | `1` for both secrets in test and prod until a rotation |
| Gate exit codes | every step's non-zero code fails the gate; exit 5 only tolerated for the touched-files integration step; CI shell `bash -eo pipefail` |
| Declared configuration schema | the schema accepts exactly what the service accepts: `peer_pool_level` ∈ {c10, c20, c30} (country is not a pool level, backlog P6-06) and `weight` ∈ [0, 1]; slot uniqueness is the one rule checked by the service only; `config_version` is an integer ≥ 1 (the example config uses `1`) |
| Zero weight | a component with `weight` 0 is computed and listed in `contributions` with weight and contribution 0, never in `absent_criteria`; the others are renormalized among themselves; when every present component weighs 0 the score is 0 (ties are ordered by `chw_id`, as everywhere) |
| `smoke.sh` alone | read-only, so it does not ask for `CONFIRM_PROD`; `promote.sh prod` still does |

## 9. Open decisions

- Weights per criterion, with clinical and MEAL teams.
- Predictor choice by backtest against observed supervision findings.
- Peer pool level (site, health area or supervision area).
- Config editing UI in the catalog (structured editor over the signed `configuration` field).
- Meaning of `i13..i16`.
- Whether `country` becomes a peer pool level (cross-site pools within a country).
