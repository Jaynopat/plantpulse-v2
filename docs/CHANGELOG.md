# PlantPulse v2 - Changelog

What was built in each phase, and the real test output. Phase 1 created this file.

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
