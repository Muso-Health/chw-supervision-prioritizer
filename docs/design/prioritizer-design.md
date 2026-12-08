# CHW supervision prioritizer — design

## 1. Purpose and scope

Supervisors cannot visit every community health worker (CHW) every month. The prioritizer
ranks the CHWs of a peer pool by **predicted supervision priority** for the next supervision
round, and explains each position with per-criterion contributions.

It is one bounded context, `prioritizer`, deployed as a **stateless** HTTP service:

- inputs: the monthly fact table `chw_priority_inputs` (BigQuery);
- config: the scoring model, governed in the data catalog as the AI system's signed
  `own_instructions` (a local `config.example.json` is the fallback for development);
- output: a JSON ranking, synchronously, per request.

**Persistence.** There is no application database. Nothing the service computes has to
outlive the request: inputs and config have their own systems of record. Add persistence only
if persistent state appears (e.g. storing issued rankings for audit, or supervisor feedback on
them), and then with its own design.

## 2. Data model

### 2.1 `chw_priority_inputs`

Grain: **one row per month × CHW** (`c40`).

| Column | Meaning |
| --- | --- |
| `month` | `DATE`, first day of the month |
| `c40_chw_id`, `c40_chw_name` | the CHW |
| `c40_chw_area_uuid`, `c40_chw_area_name` | the CHW's catchment area |
| `cscom_area` | community health centre area |
| `c30_supervisor_area_uuid`, `c30_supervisor_area_name` | supervision area — the **ranking unit** |
| `c30_supervisor_uuid`, `c30_supervisor_name` | the supervisor |
| `c20_health_area_uuid`, `c20_health_area_name` | health area |
| `c10_site_uuid`, `c10_site_name` | site — the default **peer pool** |
| `definition_created_at` | when the slot definitions in force were created |
| `i1` … `i16` | the CHW's indicator values for the month (nullable `FLOAT64`) |
| `computed_at` | when the row was computed |

If a month is recomputed, the row with the latest `computed_at` wins.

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
  "config_version": "1",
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
        "pass_threshold": 60, "min_score": 0, "max_score": 100,
        "half_life_months": 3, "gap": [0.4, 0.6]
      }
    }
  ]
}
```

Rules: `peer_pool_level` ∈ {`c10_site_uuid`, `c20_health_area_uuid`,
`c30_supervisor_area_uuid`}; `predictor.model` ∈ {naive, ewma, holt} with parameters in
`(0, 1]`; components non-empty, `slot` ∈ i1..i16, `indicator_id` and `criterion` non-empty,
criteria unique, `weight > 0` (renormalized at scoring time), `normalization` ∈ {percentile,
direct}; `params.transform` ∈ {identity, reaccreditation, objective, feedback} with its own
parameters validated. An invalid config is never used: readiness reports `CONFIG_INVALID`.

### 4.2 Source of truth

The active config is the catalog AI system's **signed `own_instructions`** JSON:

- editing the scoring model = publishing a new AI-system definition version whose
  `own_instructions` holds the new config; signing both stages confirms it;
- **active = the highest confirmed version**; pending versions are ignored;
- each component's `indicator_id` references a catalog indicator, so the catalog knows which
  indicators feed the AI system;
- the service reads it through the catalog `/service` API with a service-account API key:
  `GET /service/ai-systems/{slug}` (version history) then
  `GET /service/ai-systems/{slug}/versions/{version}` (definition with `own_instructions`);
  cached 60 s per instance;
- `config_version` is echoed in every response for traceability.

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
      "prompt": {"mode": "none",
                 "reason": "deterministic tool, config governed via own_instructions"}
    }
  }
  ```

- a static credential in `X-Api-Key`, checked by the service itself in constant time (the
  platform allows unauthenticated invocation).

Trial calls post a `text` field holding the same JSON request (multipart/form-data when files
are attached, form-urlencoded otherwise), carry `X-Request-Id` (echoed back) and are never
redirected.

Registration (reference only):

1. `POST /ai-systems` with the definition (purpose, input, output, limits, output review,
   components, `own_instructions` = the config JSON).
2. Sign both validation stages of the version, which confirms it.
3. `PUT /ai-systems/{slug}/manifest-url` with `https://<host>/.well-known/ai-system-manifest.json`.
4. `PUT /ai-systems/{slug}/trial-settings` with the credential header value.
5. Issue a `/service` API key for the service account the prioritizer uses to read its config.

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
    "absent_criteria": ["community_feedback"]
  }]
}
```

Invariants: `priority_score ∈ [0, 1]`; per CHW `Σ contribution = priority_score`, contributions
sorted descending, `contribution = weight · n`, weights sum to 1; excluded criteria appear in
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
- Secrets from Secret Manager (trial credential, catalog API key), mounted by name.
- `scripts/deploy/promote.sh test|prod`: build → deploy → smoke; the image tag is the commit,
  so prod at a tested commit reuses its image; prod requires `CONFIRM_PROD=yes`; `DRY_RUN=1`
  prints only.
- Without BigQuery, a deterministic synthetic generator (`scripts/seed_fake_inputs.py`) feeds
  the whole pipeline.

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
| Reaccreditation scale (example) | 0–100, pass at 60 |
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
| Catalog config | highest confirmed version, cached 60 s |
| Recomputed months | latest `computed_at` wins |
| Synthetic data | seed 7, ending 2026-11, 12 months, 3 sites × 2 health areas × 2 supervision areas × 5 CHWs |

## 9. Open decisions

- Weights per criterion, with clinical and MEAL teams.
- Predictor choice by backtest against observed supervision findings.
- Peer pool level (site, health area or supervision area).
- Config editing UI in the catalog (structured editor over `own_instructions`).
- Meaning of `i13..i16`.
