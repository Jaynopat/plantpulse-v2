# Final verification run - all phases (2026-11-03)

Written for the capstone report: one uninterrupted run of `pytest` and `scripts/check_phase.py 1..8`
against the live stack (both compose files, profiles `monitoring` + `container`; API in Docker;
Node-RED v2 via `scripts/start-nodered.ps1`). Output pasted unedited.

| Step | Result |
|---|---|
| pytest | 80 passed |
| Phase 1 | 16/16 PASS |
| Phase 2 | 8/8 PASS |
| Phase 3 | 8/8 PASS |
| Phase 4 | 7/9 in the sequential run (expected, see note) -> 9/9 PASS after starting a replay |
| Phase 5 | 8/8 PASS |
| Phase 6 | 7/7 PASS |
| Phase 7 | 3/3 PASS |
| Phase 8 | 5/5 PASS |

**Note on Phase 4.** The last Phase 3 check calls `POST /admin/reset` ("state reset for Phase 4") on purpose,
so immediately afterwards there is no telemetry "since the last reset". The two data checks therefore fail
until a replay runs. 'Start replay v2' was then pressed and Phase 4 was re-run: 9/9 PASS (second block below).
Secrets were not rotated before this run (rotation would invalidate the signed model bundles and stored results).

## Sequential run

```
=== run started 2026-11-03 20:34:12 ===
=== pytest ===
============================= 80 passed in 35.57s =============================

=== check_phase 1 ===
PlantPulse v2 - Phase 1 checks

[PASS] .env has every secret, all random (no CHANGE_ME)
       12 secrets, each >= 32 chars and unique
[PASS] config/nodered.env exists and has no admin/model-signing secrets
       least-privilege subset only
[PASS] secrets and data are git-ignored
       .env, config/nodered.env, data/PdM_telemetry.csv
[PASS] Docker ports bound to 127.0.0.1 only
       127.0.0.1:8883, 127.0.0.1:5432, 127.0.0.1:3000
[PASS] all 11 tables exist
       11 tables
[PASS] telemetry and predictions are hypertables
       predictions, telemetry
[PASS] roles pp_ingest, pp_api, pp_readonly can log in
       3 roles
[PASS] PUBLIC has no table privileges
       none
[PASS] pp_ingest is denied SELECT on alerts
       refused as expected: permission denied for table alerts
[PASS] pp_ingest can INSERT into rejected_messages
       allowed (rolled back)
[PASS] pp_api is denied SELECT on failures (no ground truth at serving time)
       refused as expected: permission denied for table failures
[PASS] pp_api is denied DELETE on telemetry
       refused as expected: permission denied for table telemetry
[PASS] pp_readonly is denied INSERT on telemetry
       refused as expected: permission denied for table telemetry
[PASS] reference data loaded (counts > 0)
       machines=100, maintenance=3286, errors=3919, failures=761
[PASS] Grafana is up (http://127.0.0.1:3000/api/health)
       { "database": "ok", "version": "11.3.0", "commit": "d9455ff7db73b694db7d412e49a6
[PASS] HiveMQ accepts an MQTT connection (1883 plain; after Phase 5: 8883 TLS + login)
       CONNACK rc=0 on 8883 (TLS, user ingest) - secured broker from Phase 5

16/16 PASS - phase complete
exit code: 0

=== check_phase 2 ===
PlantPulse v2 - Phase 2 checks

[PASS] production model is a v2 monotone model and its signed manifest verifies
       20261102-005351-v2, mean PR-AUC 0.9896
[PASS] three runs exist (v2, v1 ablation, v2 no-monotone), each with all artifacts
       20261102-005351-v2, 20261102-005437-v1, 20261102-005515-v2-nomono
[PASS] every run verifies with the signing key
       3 bundles
[PASS] no pickle/joblib files under models/
       none
[PASS] tampered copy of the production model is refused
       refused: comp3.txt has been modified (SHA-256 does not match the manifest)
[PASS] production metadata: thresholds (critical >= warning), quality limits, drift reference
       4 components, 38 drift features, fallback used: none
[PASS] production report has maintenance-level metrics
       121/121 test failures detected
[PASS] replay file built from the test period (+168 h warm-up)
       8195 rows, machines [13, 15, 20, 21, 37], from 2015-10-25 00:00

8/8 PASS - phase complete
exit code: 0

=== check_phase 3 ===
PlantPulse v2 - Phase 3 checks

[PASS] API /health and /ready answer; production model and reference data loaded
       model 20261102-005351-v2, 100 machines, db connected
[PASS] POST /score without / with a wrong X-API-Key -> 401
       401, 401
[PASS] bad input -> 422 (extra field, bad asset_id, missing field)
       422, 422, 422
[PASS] valid reading -> 200 with production model_version; duplicate msg_id not scored
       200, 20261102-005351-v2, quality OK, risk 0.0003, severity NONE; duplicate -> ['DUPLICATE_MSG_ID']
[PASS] admin endpoints need X-Admin-Key (API key is not enough)
       401 x 4
[PASS] /metrics needs the bearer token
       401, 401, 200 with pp_* metrics
[PASS] feedback links with a bad token are refused (GET and POST)
       403, 403
[PASS] startup recorded in audit_log; state reset for Phase 4
       8 startup entries, latest 2026-11-03 03:14:42 UTC

8/8 PASS - phase complete
exit code: 0

=== check_phase 4 ===
PlantPulse v2 - Phase 4 checks

[PASS] flow file is up to date with nodered/functions/*.js and contains no secrets
       13 function nodes, no secret values, DB settings via env
[PASS] store / rejection SQL runs as pp_ingest, feeds as pp_readonly (pre-flight, rolled back)
       store (scored + unscored), rejection insert, 3 dashboard feeds OK
[PASS] v1 Node-RED untouched (flows identical to the Phase 0 backup); v2 uses its own userDir
       C:\Users\User\.node-red unchanged; v2 in nodered/userdir
[PASS] Node-RED editor requires a login (adminAuth)
       GET /flows without login -> 401
[PASS] Node-RED (1880) and API (8000) not reachable from the network address
       192.168.1.69:1880 and 192.168.1.69:8000 refused
[PASS] deployed e-mail node: server/port exactly ${PP_SMTP_HOST}/${PP_SMTP_PORT}, credentials saved
       1 e-mail node(s) OK; credentials file present (encrypted)
[FAIL] telemetry arriving since the replay started
       AssertionError: no telemetry since the last reset - click 'Start replay v2' in Node-RED
[FAIL] predictions carry the production model_version, msg_id and features
       AssertionError: no predictions since the last reset
[PASS] API restart resumes the current replay (warm start ignores earlier replays; no OUT_OF_ORDER)
       warm start loads 0 readings from this replay only; 0 OUT_OF_ORDER
[INFO] data quality since replay start
       none yet
[INFO] most common quality flags
       none
[INFO] prediction severities
       none yet
[INFO] alerts opened since replay start: 0
       none yet
[INFO] rejected MQTT messages
       none (no attacks / no bad messages)
[INFO] technician feedback
       none yet

7/9 PASS, 2 FAIL
exit code: 1

=== check_phase 5 ===
PlantPulse v2 - Phase 5 checks

[PASS] private CA + broker certificate: EC P-256, SAN localhost/127.0.0.1/hivemq/pp2-hivemq, signed by the CA
       broker cert valid until 2029-02-04; SAN 127.0.0.1, hivemq, localhost, pp2-hivemq
[PASS] RBAC users: only edge-gw (PUBLISH) and ingest (SUBSCRIBE), hashed; sample users and allow-all removed
       2 users, hashed (salted SHA-512); broker extensions: hivemq-file-rbac-extension only
[PASS] plain MQTT 1883 is closed; 8883 is bound to 127.0.0.1 only
       8883/tcp -> 127.0.0.1:8883
[PASS] TLS on 8883 verifies with the private CA (TLS 1.2+), and is refused with only public CAs
       TLSv1.3 TLS_AES_128_GCM_SHA256; public-CA-only client refused (certificate verify failed)
[PASS] anonymous and wrong-password connections are refused
       anonymous -> CONNACK rc=4, wrong password -> CONNACK rc=5 (0 would be accepted)
[PASS] edge-gw: connects but SUBSCRIBE refused; ingest: SUBSCRIBE granted but PUBLISH not delivered
       edge-gw SUBACK [128]; ingest SUBACK [1]; ingest PUBLISH disconnected by broker, not delivered
[PASS] Node-RED broker nodes: TLS on, server certificate verified, CA = broker/certs/ca.crt, logins match .env
       edge identity = edge-gw, ingest identity = ingest; TLS + verify on; passwords match .env
[PASS] replay data arrives over the secured broker (telemetry stored since the TLS broker started)
       21338 readings since broker start 02:24:18 UTC, last 03:44:15, 0 rejected

8/8 PASS - phase complete
exit code: 0

=== check_phase 6 ===
PlantPulse v2 - Phase 6 checks

[PASS] Grafana datasources provisioned: TimescaleDB as pp_readonly (health OK) + Prometheus
       pp2-tsdb (grafana-postgresql-datasource, user pp_readonly): Database Connection OK; pp2-prom provisioned
[PASS] dashboard 'PlantPulse v2' in folder PlantPulse, range 2015-10-25..2016-01-01, required panels present
       25 panels incl. Failure risk per machine, Vibration per machine, Alerts, Rejected MQTT messages by reason, 'Did we warn in time?', drift
[PASS] every SQL panel runs through Grafana without error; risk/vibration/alerts/warn panels return data
       13 SQL panels OK; 'Did we warn in time?': 13 of 15 failures warned
[PASS] Prometheus ready and the decision-service target is UP (scraped with the bearer token)
       target http://host.docker.internal:8000/metrics up; pp_model_info version 20261102-005351-v2
[PASS] drift metrics recorded for every model feature (latest scripts/drift_report.py run)
       38 features at 2026-11-02 23:20 UTC: DRIFT=6, OK=30, WARN=2
[PASS] CI workflow has secret check, pytest, bandit and pip-audit; its secret-check step passes locally
       8 steps; secret check (the CI step itself, run locally): secret check passed
[PASS] secured broker still in place (1883 closed, 8883 open) after starting the monitoring profile
       1883 closed, 8883 TLS open

7/7 PASS - phase complete
exit code: 0

=== check_phase 7 ===
PlantPulse v2 - Phase 7 checks

[PASS] every experiment produced its CSV / PNG in experiments/results
       attack_spoof_baseline.csv (6 rows), attack_spoof_secured.csv (11 rows), attack_spoof_stolen_key.csv (3 rows), poisoning.csv (14 rows), evasion.csv (18 rows), resilience.csv (7 rows); 2 PNG
[PASS] docs/results_security.md: every number appears in experiments/results/*.csv (no invented numbers)
       115 distinct numbers, all found in experiments/results/*.csv
[PASS] resilience tests R1-R6 all have an observed result (none pending)
       R1 PASS, R2 FAIL (finding), R2b PASS (with limitation), R3 PARTIAL (data lost), R4 PASS, R5 PASS, R6 PASS

3/3 PASS - phase complete
exit code: 0

=== check_phase 8 ===
PlantPulse v2 - Phase 8 checks

[PASS] API runs in the container: healthy, uid 10001, read-only filesystem, no capabilities, 127.0.0.1 only
       healthy; user 10001; read-only rootfs; cap_drop ALL; no-new-privileges; 127.0.0.1:8000; models mounted ro
[PASS] inside the container: cannot write files, runs as uid 10001
       write to /app refused: Read-only file system; uid 10001
[PASS] container gets ONLY the 10 variables the API needs (no superuser password, no HMAC master)
       10 API variables (names only checked, values not printed), nothing else from .env
[PASS] image contains no secrets and no model files (.dockerignore)
       0 secret / model files under /app in the image
[PASS] decision service answering on 127.0.0.1:8000 is the container (model verified at its startup)
       model 20261102-005351-v2, db connected, startup audited at container start 03:14:38 UTC

5/5 PASS - phase complete
exit code: 0

```

## Phase 4 re-run with the replay running

```
PlantPulse v2 - Phase 4 checks

[PASS] flow file is up to date with nodered/functions/*.js and contains no secrets
       13 function nodes, no secret values, DB settings via env
[PASS] store / rejection SQL runs as pp_ingest, feeds as pp_readonly (pre-flight, rolled back)
       store (scored + unscored), rejection insert, 3 dashboard feeds OK
[PASS] v1 Node-RED untouched (flows identical to the Phase 0 backup); v2 uses its own userDir
       C:\Users\User\.node-red unchanged; v2 in nodered/userdir
[PASS] Node-RED editor requires a login (adminAuth)
       GET /flows without login -> 401
[PASS] Node-RED (1880) and API (8000) not reachable from the network address
       192.168.1.69:1880 and 192.168.1.69:8000 refused
[PASS] deployed e-mail node: server/port exactly ${PP_SMTP_HOST}/${PP_SMTP_PORT}, credentials saved
       1 e-mail node(s) OK; credentials file present (encrypted)
[PASS] telemetry arriving since the replay started
       362 rows since 01:37:02, replay clock at 2015-10-28 00:00, last insert 01:38:17
[PASS] predictions carry the production model_version, msg_id and features
       378 predictions, all model 20261102-005351-v2, msg_id set, 38 features each
[PASS] API restart resumes the current replay (warm start ignores earlier replays; no OUT_OF_ORDER)
       warm start loads 379 readings from this replay only; 0 OUT_OF_ORDER
[INFO] data quality since replay start
       OK=380, BAD=1
[INFO] most common quality flags
       RANGE_rotate=1
[INFO] prediction severities
       NONE=377, INFO=2, WARNING=1
[INFO] alerts opened since replay start: 0
       none yet
[INFO] rejected MQTT messages
       none (no attacks / no bad messages)
[INFO] technician feedback
       none yet

9/9 PASS - phase complete

```
