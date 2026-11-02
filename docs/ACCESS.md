# PlantPulse v2 - Access sheet

Every link, host, username and password location, updated as each phase is built.
Created in Phase 1. Everything listens on **127.0.0.1 only** (not reachable from the network).

**Passwords are not written in this file on purpose.** This file is committed to git, and
CLAUDE.md rule 5 says secrets never go into git. Each password lives in `.env` (git-ignored)
under the name shown below. The password is the long random text AFTER the `=` sign, not the
name itself.

## How to see a password

In PowerShell, from the `plantpulse_v2` folder (replace the name with the one you need):

```powershell
(Select-String -Path .env -Pattern '^GRAFANA_ADMIN_PASSWORD=(.*)$').Matches[0].Groups[1].Value
```

Or open `.env` in VS Code and copy the text after the `=` on that line.

## Services

| Service | Phase | Link / host | Username | Password (`.env` line) | Notes |
|---|---|---|---|---|---|
| **Grafana** (web) | 1 | http://localhost:3000 | `admin` | `GRAFANA_ADMIN_PASSWORD` | Dashboards arrive in Phase 6 |
| **TimescaleDB** (superuser) | 1 | host `127.0.0.1`, port `5432`, database `plantpulse` | `pp_admin` | `POSTGRES_PASSWORD` | Setup scripts only (load_reference, check_phase) |
| TimescaleDB (ingest) | 1 | same | `pp_ingest` | `PP_INGEST_PASSWORD` | Node-RED writes the stream with this |
| TimescaleDB (API) | 1 | same | `pp_api` | `PP_API_PASSWORD` | Decision service (Phase 3) |
| TimescaleDB (read-only) | 1 | same | `pp_readonly` | `PP_READONLY_PASSWORD` | Grafana + dashboard feeds; safe for browsing data |
| **HiveMQ** (MQTT broker) | 1 | `127.0.0.1:1883` | none | none | No auth yet; TLS on 8883 + users from Phase 5 |

**Phase 2 (no new logins):** model files are signed with `PP_MODEL_SIGNING_KEY` from `.env`.
Without it, `python -m ml.train_v2`, `ml.promote` and `scripts/verify_model.py` stop with a clear
message. If this key changes, existing models no longer verify and must be retrained.

Connecting to the database with a tool such as pgAdmin or DBeaver: use the host/port/database
above, user `pp_readonly`, password from `PP_READONLY_PASSWORD`.

## Coming in later phases (filled in when built)

| Service | Phase | Link / host | Credential |
|---|---|---|---|
| Decision service (FastAPI) | 3 | http://127.0.0.1:8000 | header `X-API-Key` = `PP_API_KEY`; admin `X-Admin-Key` = `PP_ADMIN_KEY` |
| Node-RED editor + Dashboard | 4 | http://localhost:1880 | set in Phase 4 |
| HiveMQ TLS + users `edge-gw`, `ingest` | 5 | `127.0.0.1:8883` | set in Phase 5 |
| Prometheus | 6 | set in Phase 6 | set in Phase 6 |

## v1 (fallback, separate folder)

v1 uses the same ports, so only one stack runs at a time. v1 Grafana was `admin` / `admin` and
its database `plantpulse` / `plantpulse`. To switch back: `docker compose stop` in `plantpulse_v2`,
then `docker compose start` in `C:\Users\User\plantpulse`.
