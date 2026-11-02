# PlantPulse v2 - Changelog

What was built in each phase, and the real test output. Phase 1 created this file.

## Phase 3 - The secured decision service (2026-11-02)

### Built
- `plantpulse/dataquality.py`: OK/SUSPECT/BAD gate using learned limits (BAD: missing/NaN, duplicate
  msg_id (last 500/machine), out-of-order, out of range; SUSPECT: gap > 2 h, step, stuck x6, unknown machine).
- `plantpulse/alerting.py`: one alert per machine; open after 3 consecutive OK readings >= WARNING;
  suppression 6 h after maintenance / 24 event-hours after dismiss; escalate (notify), update (no notify),
  close after 3 cool readings (< 0.7 x warning, no anomaly); confirm/dismiss feedback.
- `plantpulse/service.py`: `DecisionService` (lock; gate -> 168 h history -> shared features ->
  calibrated risks -> severity + vibration rule layer -> top-3 drivers -> alert lifecycle -> JSON).
- `plantpulse/db.py`: pp_api role, autocommit, UTC, never crashes (log + reconnect).
- `api/app.py`: endpoints from CLAUDE.md section 6; `hmac.compare_digest`; token-bucket rate limit (429);
  Pydantic `extra="forbid"`, `allow_inf_nan=False`, asset_id regex + must match machine_id; startup aborts
  if the model manifest fails; Prometheus metrics (7); feedback GET shows a page, POST acts.
- `plantpulse/security.py`: feedback tokens. `plantpulse/features.py`: `last_maintenance_ns`, `counts`.
- Tests: `test_dataquality.py` (10), `test_alerting.py` (11), `test_api.py` (20), feedback-token tests (+2),
  smoke test now streams through `DecisionService` and opens an alert (+1).
- `scripts/check_phase.py`: Phase 3 checks (run against the live API + DB).

### Decisions
- Critical threshold: option A (spec unchanged). Since critical = warning in the production model,
  model alerts are CRITICAL; WARNING comes from the vibration rule layer.
- A SUSPECT reading resets the alert streak (conservative choice; spec only says it never counts).
- The DecisionService smoke test compares with batch features over the readings the gate ACCEPTED.
  First run failed because the synthetic data contains genuine extremes the range gate rejects
  (the gate was right; the test's "no BAD readings" assumption was wrong). It still asserts < 1% BAD.

### Test results
- `python -m pytest` -> **66 passed** in 29 s.
- `uvicorn api.app:app` startup log: "Model verified and loaded: 20261102-005351-v2 (signed manifest OK,
  38 features ...)", "Reference data loaded: 100 machines, 3286 maintenance records, 3919 error records",
  "Database: connected (role pp_api)".
- `python scripts/check_phase.py 3` -> **8/8 PASS** (401/401; 422 x3; 200 + duplicate not scored;
  admin 401 x4; metrics 401/401/200; feedback 403/403; audit_log startup entry).
- Re-check: phase 1 16/16 PASS, phase 2 8/8 PASS.

### Finding for the report
- The learned range (0.1-99.9th percentile + 10%) labels 0.115% of all real readings BAD, but 0.8% of
  readings in the 24 h before a failure (142 of 17,201): genuine pre-failure extremes are 7x more likely
  to be rejected. 13 of the 8,195 replay rows will be BAD. A BAD reading is skipped (not scored, does not
  break an alert streak), so the effect on alerts is small - but it is a real security-vs-sensitivity
  trade-off worth discussing.

## Phase 2 - The v2 model (2026-11-02)

### Built
- `plantpulse/features.py`: ONE feature definition for training (pandas time-based rolling) and live
  scoring (numpy, one reading at a time); ddof=0 everywhere; `RefData` (sorted int64-ns arrays);
  error counts in (t-24h, t]; hours since replacement strictly before t; `monotone_for`; `vibration_zscore`.
- `plantpulse/training.py`: labels (fail within 24 h), time split with 24 h embargo, healthy rows
  down-sampled to 20% in train only, one LightGBM per component (monotone, scale_pos_weight <= 50),
  isotonic calibration as JSON, cost-based warning + precision-based critical (agreed fallback,
  recorded as `critical_fallback`), test + maintenance-level metrics, learned data-quality limits,
  drift reference, report.md, evaluation.png.
- `plantpulse/model.py`: `ModelBundle.load` verifies the manifest and loads from the verified bytes;
  registry (`models/registry.json`); `promote()` refuses a PR-AUC drop > 0.01 unless forced.
- `plantpulse/security.py`: SHA-256 of every bundle file + HMAC-SHA256 signed manifest.
- `ml/train_v2.py`, `ml/promote.py`, `ml/prep_data_v2.py`, `scripts/verify_model.py`.
- Tests: `tests/conftest.py` (synthetic Azure-shaped data), `helpers.py`, `test_features_parity.py`,
  `test_security.py`, `test_pipeline_smoke.py`. `pytest.ini` gained `pythonpath = .`.
- `scripts/check_phase.py`: Phase 2 checks. `docs/results_model_comparison.md`.

### Decisions applied
- Decision 3 (critical fallback) - used by all 4 components of the v1 ablation, none in production.
- Decision 4 - only a default run (v2, monotone) may auto-become production; ablations never do.
- The DecisionService + alert part of the smoke test is deferred to Phase 3 (the class is built there).

### Test results
`python -m pytest -v` -> **22 passed** in 25.45 s (feature parity x4 incl. v1, hours_since at failure,
v1 set, ddof=0, half-open error window, monotone signs, z-score; manifest x6; smoke x6).

Real Azure data (each run 27-36 s):

| Run | Version | Mean PR-AUC | Failures detected |
|---|---|---|---|
| v2 (production) | 20261102-005351-v2 | 0.9896 | 121/121 |
| v1 features | 20261102-005437-v1 | 0.2491 | 121/121 |
| v2 no monotone | 20261102-005515-v2-nomono | 0.9911 | 121/121 |

- `verify_model.py --demo-tamper`: `REFUSED tampered copy: comp1.txt has been modified` and
  `REFUSED wrong key: bad signature` (exit 0).
- `prep_data_v2`: 8,195 rows, machines 13, 15, 20, 21, 37, 2015-10-25 -> 2016-01-01, 15 failures,
  about 27 min at 5 msg/s.
- `python scripts/check_phase.py 2` -> **8/8 PASS**.

### Findings to discuss (see docs/results_model_comparison.md)
- With v2 features, warning precision is already >= 0.8, so critical = warning for every component:
  model-based alerts are always CRITICAL; WARNING only comes from the vibration rule layer.
- Median lead time is 23 h for every run, which is the ceiling set by the 24 h label window.
- Leak check: errors at a failure hour are rare (4 of 3,919); the models rely mainly on 24 h sensor means.

## Phase 1 - Secrets, Docker stack, database, reference data (2026-11-02)

### Decisions agreed before building (fill gaps in CLAUDE.md)
1. **Device key**: `device_key = hex(HMAC-SHA256(PP_HMAC_MASTER, asset_id))`; the 64-char hex
   string is the HMAC key for the body. A Python <-> Node-RED cross-language test must exist (Phase 4).
2. **SMTP** settings (`PP_SMTP_HOST/PORT/USER/PASSWORD`, `PP_ALERT_TO`) live in `config/nodered.env`
   (git-ignored), left blank by `gen_secrets.py` for Jane to fill in. If the e-mail node cannot read
   its password from an env var, Jane enters it in the node (encrypted with credentialSecret).
3. **Critical threshold fallback**: if no threshold reaches val precision >= 0.8,
   `critical = min(0.99, max(warning*1.5, warning+0.1))`, never below warning; recorded in metadata.json.
4. **Training order**: `python -m ml.train_v2` first (becomes production); the v1 ablation and
   `--no-monotone` runs must not replace production.

### Built
- Repo skeleton: `README.md`, `requirements.txt` (exact pins), `requirements-dev.txt`, `pytest.ini`,
  `.gitignore` (secrets, data, models, venv), `.gitattributes` (LF for `.sh`/`.sql`/`.yml`).
- `config/plantpulse.yaml`: Jane's chosen settings (CLAUDE.md section 4).
- `plantpulse/config.py`: loads YAML settings + secrets from `.env`; no secrets in code.
- `scripts/gen_secrets.py`: `secrets.token_urlsafe(32)` for every secret -> `.env`; least-privilege
  subset -> `config/nodered.env`. Re-runs keep existing values and add only missing keys.
- `docker-compose.yml`: HiveMQ CE 2024.9, TimescaleDB 2.17.2-pg16, Grafana 11.3.0; all ports on
  127.0.0.1; own project/containers/volumes (`pp2-*`) so v1 is untouched; TCP health check.
- `db/init/001_schema.sql`: reference tables, `telemetry` + `predictions` hypertables, alerts
  (database-enforced "one open alert per machine"), alert_feedback, rejected_messages, audit_log,
  drift_metrics. No retention policy (2015 replay timestamps).
- `db/init/002_roles.sh`: `pp_ingest`, `pp_api`, `pp_readonly`; REVOKE ALL FROM PUBLIC;
  `pp_api` gets no SELECT on `failures` (no ground truth at serving time).
- `scripts/load_reference.py`: loads machines/maintenance/errors/failures in one transaction (UTC).
- `scripts/check_phase.py`: Phase 1 checks; permission checks really attempt the forbidden action.

### Choices worth explaining
- Superuser is `pp_admin` with a random password (v1 used `plantpulse/plantpulse`); only setup
  scripts use it.
- Init scripts are mounted as `100_`/`101_` so TimescaleDB's own init scripts still run first.

### Test results
`python scripts/check_phase.py 1` -> **16/16 PASS** (exit code 0):

```
[PASS] .env has every secret, all random (no CHANGE_ME)          12 secrets, each >= 32 chars and unique
[PASS] config/nodered.env exists and has no admin/model-signing secrets
[PASS] secrets and data are git-ignored                          .env, config/nodered.env, data/PdM_telemetry.csv
[PASS] Docker ports bound to 127.0.0.1 only                      127.0.0.1:1883, 127.0.0.1:5432, 127.0.0.1:3000
[PASS] all 11 tables exist
[PASS] telemetry and predictions are hypertables
[PASS] roles pp_ingest, pp_api, pp_readonly can log in
[PASS] PUBLIC has no table privileges
[PASS] pp_ingest is denied SELECT on alerts                      permission denied for table alerts
[PASS] pp_ingest can INSERT into rejected_messages               allowed (rolled back)
[PASS] pp_api is denied SELECT on failures                       permission denied for table failures
[PASS] pp_api is denied DELETE on telemetry                      permission denied for table telemetry
[PASS] pp_readonly is denied INSERT on telemetry                 permission denied for table telemetry
[PASS] reference data loaded (counts > 0)                        machines=100, maintenance=3286, errors=3919, failures=761
[PASS] Grafana is up                                             database ok, version 11.3.0
[PASS] HiveMQ accepts an MQTT connection on 127.0.0.1:1883       CONNACK rc=0 (no auth yet - Phase 5)
```

### Known follow-ups
- `fastapi==0.111.1` (required by CLAUDE.md) pins `starlette==0.37.2`, which `pip-audit` may flag;
  review when CI is added in Phase 6.
- MQTT on 1883 is still unauthenticated plaintext until Phase 5.
