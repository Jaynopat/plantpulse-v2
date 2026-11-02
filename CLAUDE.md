# CLAUDE.md — PlantPulse v2 build blueprint

You are helping Jane (beginner at coding with AI, experienced in Power Automate / SharePoint) upgrade
PlantPulse v1 into PlantPulse v2 for her master's capstone (Northeastern). Deadline is close.
Read this whole file before every phase. Build ONLY the phase you are asked for, run its tests,
show the real output, then STOP and wait.

## 0. Working rules (always follow)

1. **One phase at a time.** Do not start the next phase until Jane says so.
2. **Plan first.** Before editing, list the files you will create/change and why. Wait for approval.
3. **Run and show.** After building, run the phase's tests/checks and paste the actual output.
   Never claim something works without running it. If you cannot run something (e.g. it needs
   Docker or Node-RED running), say exactly what Jane must run and what output to expect.
4. **Never weaken a test to make it pass.** Fix the code instead. If a test is wrong, explain why first.
5. **Never put secrets in code, flow files, or git.** Secrets live in `.env` (git-ignored) and
   `config/nodered.env` (git-ignored). Use random values (Python `secrets.token_urlsafe(32)`).
6. **Do not modify the v1 folder.** v2 lives in its own folder. v1 must keep working as a fallback.
7. **Windows + PowerShell.** Jane is on Windows. Give PowerShell commands. Use `python -m <module>`
   from the repo root. Paths in config files use forward slashes.
8. **Keep it simple and explainable.** Jane must be able to explain every component in her defence.
   Prefer clear code with comments over clever code. Add a short docstring at the top of every file
   saying what it does and which phase it belongs to.
9. After each phase: update `docs/CHANGELOG.md` with what was built and the test results, and remind
   Jane to commit (`git add -A; git commit -m "Phase N: ..."`).

## 1. What v1 is (already working — do not break)

- Node-RED (local install, http://localhost:1880, tab "PlantPulse") replays `telemetry_small.csv`
  1 msg/sec → HiveMQ CE (Docker, port 1883, no auth) topic `plantpulse/telemetry/<machine_id>`.
- Node-RED subscribes, computes rolling features in a JavaScript function node (flow context, last 48
  readings), POSTs to FastAPI `/predict` (`ml/serve.py`, RandomForest `ml/model.joblib`), stores to
  TimescaleDB (Docker, user/pass/db all `plantpulse`), Dashboard 2.0 charts/table/gauge, switch
  (risk>0.7 or anomaly) → alert dedup → email.
- v1 Python: `ingest/features.py` (shared features), `ml/train.py` (random 75/25 split — inflated
  results), `ml/prep_data.py`, `ml/serve.py`.
- Dataset: Microsoft Azure Predictive Maintenance (synthetic): `PdM_telemetry.csv` (hourly
  datetime, machineID, volt, rotate, pressure, vibration), `PdM_errors.csv` (errorID error1–5),
  `PdM_maint.csv` (comp replaced comp1–4), `PdM_failures.csv` (failure comp1–4), `PdM_machines.csv`
  (model model1–4, age). 100 machines, year 2015.

**Known v1 problems v2 must fix:** no TLS/auth on MQTT; plaintext DB password in flows; open
Node-RED editor; unauthenticated model API; feature logic duplicated in JS and Python with
different std (ddof) = training-serving skew; flow-context state lost on restart; random split
leaks; only telemetry features used; joblib/pickle model loading (code-execution risk); no model
versioning; duplicate alerts (switch "check all rules" with both outputs wired); gauge query uses
`now()` against 2015 timestamps (always 0); thresholds inconsistent (0.5 vs 0.7).

## 2. v2 target architecture

```
Node-RED tab "PlantPulse v2"
 A. EDGE (simulated gateway): Start → POST /admin/reset → read data/telemetry_replay.csv → split →
    rate 5 msg/s → "Edge: build + sign" (HMAC) → MQTT publish (edge identity)
 B. INGEST: MQTT subscribe (ingest identity) → "Ingest: verify + replay guard" →
       accepted → "Prepare /score" → HTTP POST /score → "Assemble record v2" →
           out1: store telemetry+prediction (Postgres, pp_ingest role) + dashboard
           out2: "Build notification" → email (+ optional Power Automate, disabled)
           out3: API failure → "Fallback: rules only" → store raw (UNSCORED) + rate-limited notice
       rejected → "Format rejection" → rejected_messages table
 D. HEALTH: every 30 s GET /ready → node status shows model version
 E. DASHBOARD FEEDS: every 5 s read-only queries for Jane's existing Dashboard 2.0 table/gauge

FastAPI "decision service" (api/app.py): data-quality gate → shared features → calibrated
per-component LightGBM → vibration rule layer → severity → alert lifecycle → explainable JSON.

Docker: HiveMQ CE, TimescaleDB, Grafana (provisioned). Optional: Prometheus, MLflow, containerised API.
```

## 3. Repository layout (create exactly this)

```
plantpulse_v2/
  CLAUDE.md  README.md  requirements.txt  requirements-dev.txt  pytest.ini
  .env.example  .gitignore  .gitattributes  docker-compose.yml  docker-compose.secure.yml
  config/plantpulse.yaml                 # chosen settings (section 4)
  plantpulse/                            # core library (pure Python, unit-testable)
    __init__.py config.py features.py dataquality.py model.py training.py
    alerting.py security.py service.py db.py
  api/app.py  api/Dockerfile
  ml/prep_data_v2.py  ml/train_v2.py  ml/promote.py
  scripts/gen_secrets.py  load_reference.py  gen_certs.py  start-nodered.ps1  verify_model.py
          drift_report.py  check_phase.py  build_nodered_flow.py
  nodered/functions/*.js  nodered/plantpulse_v2_flows.json  nodered/settings_snippet.js
  db/init/001_schema.sql  db/init/002_roles.sh  db/optional/reset_demo.sql
  grafana/provisioning/datasources/datasources.yml  grafana/provisioning/dashboards/dashboards.yml
  grafana/dashboards/plantpulse_v2.json
  monitoring/prometheus.yml
  experiments/attack_spoof.py  poisoning.py  evasion.py  RESILIENCE_TESTS.md  results/
  tests/conftest.py (synthetic data)  test_features_parity.py  test_dataquality.py  test_alerting.py
        test_security.py  test_pipeline_smoke.py  test_api.py  js_harness.js  helpers.py
  data/ (CSVs, git-ignored)  models/ (git-ignored)  docs/CHANGELOG.md
```

`requirements.txt` (Python 3.11/3.12): pandas 2.2.x, numpy 1.26.x, scikit-learn 1.5.x,
lightgbm 4.5.x, pyyaml, python-dotenv, psycopg2-binary, fastapi 0.111.x, uvicorn, prometheus-client,
paho-mqtt 1.6.1, cryptography, matplotlib. Dev: pytest, httpx, pip-audit, bandit.

## 4. config/plantpulse.yaml (values Jane CHOOSES; training writes LEARNED values to metadata)

```yaml
data: {dir: data, train_end: "2015-09-01", val_end: "2015-11-01", embargo_hours: 24}
features:
  sensors: [volt, rotate, pressure, vibration]
  windows_h: [3, 24, 168]          # event-time windows
  v1_windows_h: [3, 24]            # for --feature-set v1 ablation
  error_ids: [error1, error2, error3, error4, error5]
  error_window_h: 24
  components: [comp1, comp2, comp3, comp4]
  machine_models: [model1, model2, model3, model4]
  hours_since_cap: 8760
  history_h: 168
labels: {horizon_h: 24}
training:
  negative_sample_frac: 0.2        # TRAIN only
  max_scale_pos_weight: 50
  random_state: 42
  monotone: true
  lgbm: {n_estimators: 400, learning_rate: 0.05, num_leaves: 31, min_child_samples: 50,
         subsample: 0.8, subsample_freq: 1, colsample_bytree: 0.8}
thresholds: {cost_fn: 10, cost_fp: 1, critical_precision: 0.8}
anomaly: {z_window_h: 24, z_anomaly: 3.0, z_rule_warning: 4.0}
data_quality: {range_margin: 0.10, step_multiplier: 1.5, stuck_n: 6, max_gap_h: 2}
alerting: {persistence_n: 3, close_n: 3, hysteresis_ratio: 0.7, suppress_after_maintenance_h: 6,
           dismiss_suppress_h: 24, notify_min_severity: WARNING, update_min_risk_delta: 0.02}
api: {rate_limit_per_s: 50, rate_limit_burst: 100, warm_start: true, recent_msg_ids: 500}
```

## 5. ML specification

**Features (plantpulse/features.py) — ONE definition for batch (training) and streaming (API).**
- For each sensor and window w in windows_h: `<s>_mean_<w>h`, `<s>_std_<w>h` over EVENT-TIME window
  (t − w, t]. Std uses **ddof=0 everywhere**. Batch: pandas time-based `rolling(f"{w}h")`.
  Streaming: filter history timestamps > t − w, `np.mean` / `np.std`.
- `<errorX>_count_24h`: number of errors in (t − 24h, t] via `np.searchsorted` on sorted timestamps.
- `hours_since_<comp>`: hours since that component's last replacement **strictly before t**
  (searchsorted side="left" − 1), capped at 8760. Strictly-before prevents the replacement logged at
  the failure moment leaking into that row.
- `age`, one-hot `is_model1..4`. Feature order = `FeatureSpec.columns()`. v1 ablation set = windows
  [3, 24], no error/maintenance features.
- A `RefData` class holds machines, maintenance and errors as sorted int64-ns arrays per
  (machine, key); batch and streaming call the SAME methods.
- `vibration_zscore`: newest vibration vs mean/std of readings in (t − 24h, t) excluding current;
  0 if fewer than 3 past readings or std = 0.
- `monotone_for(comp)`: +1 for every `vibration_*` feature, every error count, and `hours_since_<comp>`
  for that component's model; 0 otherwise. (Security + physics: attacker cannot lower risk by
  making degradation signals look worse.)

**Labels:** `y_<comp>` = 1 if that component fails at time f with t ≤ f < t + 24h.

**Split:** train = before train_end − 24h; val = train_end … val_end − 24h; test = from val_end.
Down-sample healthy rows (no label for any component) to 20% in TRAIN only.

**Model:** one binary `lightgbm.LGBMClassifier` per component with monotone constraints,
`scale_pos_weight = min(neg/pos, 50)`. Calibrate with `IsotonicRegression` fitted on val raw scores;
store calibration as JSON `{x: X_thresholds_, y: y_thresholds_}` and apply with `np.interp`.
Thresholds from calibrated val scores: warning = grid threshold minimising 10·FN + 1·FP;
critical = lowest threshold ≥ warning with val precision ≥ 0.8 (fallback warning·1.5).

**Metrics on test (report all):** PR-AUC, ROC-AUC, precision/recall at warning, recall at
precision ≥ 0.6, and maintenance-level metrics per component: failures detected (any reading in the
24h before failure ≥ warning), median lead time (hours), false-alarm episodes per machine-month
(contiguous runs above warning with no positive label).

**Artifacts (no pickle/joblib ever):** `models/<version>/comp1..4.txt` (LightGBM
`booster_.save_model`), `calibration.json`, `metadata.json` (version, feature_set, features,
components, monotone, thresholds, quality_limits, drift_reference, metrics_test, summary.mean_pr_auc,
data_sha256, git_commit, config snapshot), `report.md`, `evaluation.png` (PR curves + calibration),
`manifest.json` = SHA-256 of every file + HMAC-SHA256 signature with `PP_MODEL_SIGNING_KEY`.
`models/registry.json` = `{production, history, promotions}`; first trained model auto-becomes
production; later ones need `python -m ml.promote <version>` which refuses if mean PR-AUC drops
more than 0.01 (unless `--force`).

**Learned data-quality limits (from train telemetry):** per sensor lo/hi = 0.1th/99.9th percentile
widened by 10% of the range; max_step = 99.9th percentile of per-machine hour-to-hour absolute
change × 1.5. **Drift reference:** decile edges + proportions per feature from val.

**ml/prep_data_v2.py:** builds `data/telemetry_replay.csv` from the TEST period (from val_end) plus a
168h warm-up before it, for the 5 machines with most test-period failures (or `--machines`).
Columns datetime (ISO `YYYY-MM-DDTHH:MM:SS`), machineID, volt, rotate, pressure, vibration, model, age.
Print the failures in the replay window so Jane knows when alerts should appear.

## 6. Decision service specification (plantpulse/service.py + api/app.py)

Per reading (thread-safe with a lock):
1. **Data-quality gate** → OK / SUSPECT / BAD. BAD: missing/NaN value, duplicate msg_id (last 500
   per machine), out-of-order event_time, out of learned range. SUSPECT: gap > 2h, step > max_step,
   same value 6 readings in a row (STUCK), machine metadata unknown. BAD readings are not scored and
   not added to history.
2. Append to per-machine history (keep 168h). Compute features with the shared code.
3. Calibrated risk per component; `failure_risk = 1 − Π(1 − p_k)`.
4. **Severity:** any p_k ≥ critical → CRITICAL; any ≥ warning → WARNING (→ CRITICAL if |z| ≥ 3);
   else |z| ≥ 4 → WARNING from rule layer (component "rule:vibration"); else |z| ≥ 3 → INFO; else
   NONE. Top component = largest p_k / warning_k.
5. **Explainability:** top 3 positive LightGBM `pred_contrib=True` contributions for the top component
   when severity ≥ WARNING → `[{feature, value, impact}]`.
6. **Alert lifecycle (plantpulse/alerting.py), one open alert per machine:** open only after 3
   consecutive OK readings at ≥ WARNING; suppressed within 6h after maintenance or within 24
   event-hours after a technician dismissal; escalate (notify) if severity rises; update if peak risk
   rises ≥ 0.02; close after 3 consecutive "cool" readings (every p_k < 0.7·warning and no anomaly).
   SUSPECT readings never count toward opening. Feedback: confirm → status confirmed; dismiss →
   closed + suppression. Returns `{action, notify, alert_id, severity, component, status, peak_risk,
   reason, drivers, confirm_url, dismiss_url}`; notify only for open/escalate at ≥ WARNING.
7. Feedback links: `/feedback/{alert_id}?action=confirm|dismiss&token=<HMAC(PP_FEEDBACK_KEY,
   "alert_id:action")[:40]>`. GET only shows a page; the page POSTs to `/feedback` (so email link
   scanners can't trigger actions).

**Response JSON:** machine_id, asset_id, msg_id, event_time, model_version, data_quality{status,flags},
scored, failure_risk, predicted_component ("none" below WARNING), severity, reasons,
risk{comp1..4}, anomaly{vibration_z, flag}, top_drivers, alert (or null), features (rounded).
Everything must be JSON-serialisable (python floats, not numpy).

**API endpoints:** GET /health (open); GET /ready (open: model_version, db, reference_data);
POST /score (header `X-API-Key`); GET /alerts/open (API key); POST /admin/reset and
POST /admin/reload-model (header `X-Admin-Key`); GET /feedback/{id}; POST /feedback (token);
GET /metrics (header `Authorization: Bearer <PP_METRICS_TOKEN>`). Use `hmac.compare_digest`,
an in-memory token-bucket rate limit, Pydantic models with `extra="forbid"`, `allow_inf_nan=False`,
regex for asset_id `^[A-Za-z0-9_-]{1,32}$` and msg_id. On startup (lifespan): verify manifest →
load bundle (abort startup if verification fails), load reference data from DB (warn and continue
if DB down), warm-start history and open alerts from DB, write `audit_log` entry. Prometheus
metrics: pp_scored_total{quality}, pp_api_rejected_total{reason}, pp_alert_events_total,
pp_score_seconds histogram, pp_failure_risk{machine_id}, pp_model_info{version},
pp_data_quality_flags_total{flag}. Run: `uvicorn api.app:app --host 127.0.0.1 --port 8000`.

DB access (plantpulse/db.py) uses role `pp_api`, autocommit, `SET TIME ZONE 'UTC'`, and never
crashes the service on DB errors (log + reconnect next call).

## 7. Security specification

**MQTT envelope (sign the exact body string — language independent):**
```json
{"v": 2, "kid": "hmac-sha256-v1", "body": "<JSON string>", "sig": "<base64 HMAC>"}
```
body = `{schema:"plantpulse.telemetry.v2", asset_id:"M007", machine_id:7, seq, msg_id, event_time,
sent_at (ISO now), values:{volt,rotate,pressure,vibration}, meta:{model, age}}`.
device_key = hex(HMAC-SHA256(PP_HMAC_MASTER, asset_id)); sig = base64(HMAC-SHA256(device_key, body)).
Topic: `plantpulse/site1/assembly/line1/M007/telemetry`. Edge seq per asset kept in flow context.

**Ingest checks, in order, reason codes:** MALFORMED_ENVELOPE (missing body/sig, body > 4096 chars),
BAD_TOPIC (not 6 levels / not telemetry), BAD_ASSET_ID (not `M\d{3}`), BAD_SIGNATURE (key derived
from the TOPIC asset; `crypto.timingSafeEqual`), MALFORMED_BODY, TOPIC_ASSET_MISMATCH, BAD_SCHEMA,
STALE_OR_FUTURE (|now − sent_at| > PP_MAX_SKEW_S, default 300), REPLAY_OR_OUT_OF_ORDER (seq ≤ last),
SEQ_JUMP (seq > last + PP_MAX_SEQ_JUMP, default 1000 — stops a stolen key locking out the device).
Node-RED function nodes load `crypto` via the Setup → Modules tab (`libs: [{var:"crypto",
module:"crypto"}]`). Secrets via `env.get("PP_...")`.

**Database roles (db/init/002_roles.sh, passwords from env):** pp_ingest = INSERT on telemetry,
predictions, rejected_messages (+ sequence) and SELECT machines; pp_api = SELECT reference, telemetry,
predictions, alerts + INSERT/UPDATE alerts + INSERT alert_feedback, audit_log, drift_metrics;
pp_readonly = SELECT all (Grafana + dashboard feeds). REVOKE ALL FROM PUBLIC.

**Broker (Phase 5):** private CA (Python `cryptography`, EC P-256) → broker cert with SAN localhost,
127.0.0.1, hivemq, pp2-hivemq → PKCS#12 keystore with Java-compatible legacy encryption
(PBESv1SHA1And3KeyTripleDESCBC, SHA1 MAC). HiveMQ `config.xml`: only a `tls-tcp-listener` on 8883
(TLSv1.3/1.2). HiveMQ File RBAC extension (downloaded by Jane from HiveMQ's GitHub releases) with
users `edge-gw` (PUBLISH only `plantpulse/+/+/+/+/telemetry`) and `ingest` (SUBSCRIBE only).
Mounting `./broker/extensions` replaces the default allow-all extension. Check the extension's README
for the exact credentials/config file names and locations — do not guess.

**Other controls:** model manifest verification; no pickle; Node-RED `adminAuth`, `credentialSecret`
from env, `uiHost: "127.0.0.1"`, `contextStorage` default localfilesystem; all Docker ports bound to
127.0.0.1; Node-RED receives only `config/nodered.env` (least privilege); `delete msg.headers` after
every HTTP call that sent a key; CI with pip-audit, bandit, secret check.

## 8. Database schema (db/init/001_schema.sql)

Reference: machines(machine_id PK, model, age), maintenance(event_time, machine_id, comp),
errors(event_time, machine_id, error_id), failures(event_time, machine_id, failure) — failures are
for evaluation/Grafana only, never read by the API.
Hypertables: telemetry(event_time, machine_id, volt, rotate, pressure, vibration, msg_id,
data_quality, quality_flags, ingested_at default now()); predictions(event_time, machine_id,
failure_risk, predicted_component, risk_comp1..4, severity, vibration_z, is_anomaly, data_quality,
model_version, top_drivers jsonb, features jsonb, msg_id, ingested_at default now()).
Decisions/governance: alerts(alert_id uuid PK, machine_id, component, severity, status, opened_at,
closed_at, peak_risk, model_version, reason, last_event, created_at, updated_at),
alert_feedback(id bigserial, alert_id, action, actor, comment, created_at),
rejected_messages(id bigserial, received_at default now(), topic, asset_id, msg_id, reason, detail),
audit_log(id bigserial, at, actor, action, detail jsonb), drift_metrics(computed_at, model_version,
feature, psi, status). No retention policy (replay uses 2015 timestamps — explain in a comment).

Node-RED store SQL: one statement — CTE inserts telemetry, then
`INSERT INTO predictions (...) SELECT ... WHERE $10::boolean` (only when scored).
**Cast every parameter explicitly** (`$1::timestamptz`, `$2::int`, `$3::float8`, `$21::jsonb`...),
otherwise Postgres infers text and fails. msg.params order (22): event_time, machine_id, volt,
rotate, pressure, vibration, msg_id, dq_status, dq_flags (comma-joined), scored, failure_risk,
predicted_component, risk_comp1..4, severity, vibration_z, is_anomaly, model_version,
top_drivers JSON string, features JSON string.

## 9. Node-RED specifics

- Write each function body as `nodered/functions/NN_name.js` (readable source) and generate the
  importable `nodered/plantpulse_v2_flows.json` with `scripts/build_nodered_flow.py`. Tab id
  `pp2_tab`, label "PlantPulse v2". Two mqtt-broker config nodes (edge identity clientid
  `pp2-edge-gw`, ingest identity `pp2-ingest`, cleansession false) with broker `${PP_MQTT_HOST}`
  and port `${PP_MQTT_PORT}`. Two `postgreSQLConfig` nodes (node-red-contrib-postgresql) using
  field type `env` for host/port/database/user/password (pp_ingest and pp_readonly). HTTP request
  nodes have empty URL (use `msg.url`), return parsed JSON. File-in node reads `msg.filename`.
  Power Automate nodes present but disabled (`"d": true`).
- `msg.ui` keeps v1 field names (machine_id, event_time, vibration, risk, component, z, is_anomaly)
  plus severity, data_quality, so Jane's existing Dashboard 2.0 widgets can be rewired unchanged.
- `scripts/start-nodered.ps1` loads `config/nodered.env` into the process then runs `node-red`.
- **Test function nodes outside Node-RED** with `tests/js_harness.js` (Node.js `new Function(msg,
  node, flow, env, RED, crypto, Buffer, code)` with mocks). Tests read the code from the generated
  flows JSON so the shipped code is what gets tested.

## 10. Tests that must exist and pass (pytest, synthetic data from tests/conftest.py)

- Feature parity: batch == streaming (rtol/atol 1e-6) on sampled rows; hours_since > 0 at a
  failure timestamp; v1 set has no error/maintenance features.
- Data quality: OK, RANGE → BAD, duplicate, out-of-order, NaN → BAD, step/gap/stuck → SUSPECT.
- Alerting: persistence opens once (dedup), interrupted streak doesn't open, open→escalate→close
  with hysteresis, SUSPECT can't open, maintenance suppression, dismiss suppresses 24h.
- Security: manifest detects tampered file and wrong key; feedback tokens; Node-RED edge signature
  verifies in Python; ingest blocks replay, tampered body, wrong topic, malformed, SEQ_JUMP and accepts
  Python-signed messages; assemble strips headers and builds 22 params; other function nodes run.
- End-to-end smoke (needs lightgbm): train tiny model → signed bundle → DecisionService streams
  one machine and reproduces batch calibrated probabilities (atol 2e-4) and opens an alert;
  tampered model refuses to load.
- API (needs fastapi, httpx): 401 without key, 422 on extra field / bad asset_id / missing field,
  200 valid with model_version, duplicate msg_id not scored, admin/metrics/feedback protected.

## 11. Phase plan (build only the phase Jane asks for)

| Phase | Build | Done when |
|---|---|---|
| 1 | Repo skeleton, requirements, config yaml, .env.example + gen_secrets.py, docker-compose.yml (HiveMQ 1883, TimescaleDB, Grafana; all 127.0.0.1), db/init schema + roles, load_reference.py, check_phase.py (phase 1 checks) | `python scripts/check_phase.py 1` all PASS (tables, hypertables, roles, pp_ingest denied SELECT on alerts, reference counts > 0, Grafana and 1883 up) |
| 2 | plantpulse/features, training, model, security(manifest); ml/train_v2, promote, prep_data_v2; scripts/verify_model; tests (parity, smoke) | pytest passes; train v2 + v1 ablation + --no-monotone each produce signed versions with report.md; `verify_model.py --demo-tamper` refuses tampered copy; replay CSV built; check_phase 2 PASS |
| 3 | dataquality, alerting, service, db; api/app.py; tests (dq, alerting, api) | pytest passes; uvicorn starts and logs model verified; check_phase 3 PASS (401/422/200, admin + metrics protected) |
| 4 | nodered/functions/*.js, build_nodered_flow.py, flows JSON, settings_snippet.js, start-nodered.ps1, JS harness tests | Jane imports the flow, replay runs; check_phase 4 PASS (telemetry + predictions arriving with production model_version, msg_id, features); alert email arrives with working confirm/dismiss links |
| 5 | gen_certs.py, docker-compose.secure.yml, phase-5 checks, attack_spoof.py | check_phase 5 PASS (1883 closed, TLS verifies, anonymous refused, edge-gw refused SUBSCRIBE, ingest connects); replay works over TLS |
| 6 | Grafana provisioning + dashboard JSON (incl. "Did we warn in time?" failures vs first alert), prometheus.yml + profile, MLflow profile (optional), drift_report.py, CI workflow | Dashboard shows data; Prometheus target up; drift metrics recorded |
| 7 | experiments: poisoning.py (label flips 0–50%, OOF screening defence), evasion.py (greedy feature-space attack, monotone vs unconstrained, budgets 0.5/1/2 sd), RESILIENCE_TESTS.md | Each script saves CSV + PNG in experiments/results; results table drafted for the report |
| 8 | api/Dockerfile (python slim, non-root uid 10001, read-only, healthcheck) + compose profile `container` | API runs in Docker; check_phase 3 still PASS |

## 12. Honesty rules for the report

The Azure dataset is synthetic and hourly; vibration is a single averaged value, not a waveform.
Never invent metrics: every number Jane reports must come from a file the code produced
(`models/<version>/report.md`, `experiments/results/*.csv`). If a defence does not help, report that.
