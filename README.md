# PlantPulse v2

Secure, explainable predictive maintenance on the Microsoft Azure Predictive Maintenance
dataset (synthetic, hourly). Capstone project, Northeastern University. PlantPulse v1 lives
in its own folder and is not modified.

The full design is in [CLAUDE.md](CLAUDE.md); what has been built so far is in
[docs/CHANGELOG.md](docs/CHANGELOG.md).

## Quick start (Windows PowerShell, from this folder)

v1 and v2 use the same ports, so stop v1's Docker stack first.

```powershell
# 1. Python environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt

# 2. Random secrets -> .env and config/nodered.env (both git-ignored)
python scripts/gen_secrets.py

# 3. Docker stack: HiveMQ (1883), TimescaleDB (5432), Grafana (3000), all on 127.0.0.1 only
docker compose up -d
docker compose ps          # wait until pp2-tsdb shows "healthy"

# 4. Reference data (machines, maintenance, errors, failures) from data/PdM_*.csv
python scripts/load_reference.py

# 5. Check the phase
python scripts/check_phase.py 1

# Phase 5: secured broker (TLS 8883 + RBAC users). Needs the HiveMQ File RBAC extension unzipped into
# broker/extensions/hivemq-file-rbac-extension/ (download from HiveMQ's GitHub releases).
python scripts/gen_certs.py
docker compose -f docker-compose.yml -f docker-compose.secure.yml up -d
python scripts/check_phase.py 5

# Phase 6: Grafana dashboard + Prometheus + drift (keep BOTH compose files so the broker stays on TLS)
docker compose -f docker-compose.yml -f docker-compose.secure.yml --profile monitoring up -d
python scripts/drift_report.py
python scripts/check_phase.py 6

# Phase 8: the decision service in a hardened container (stop local uvicorn first)
docker compose -f docker-compose.yml -f docker-compose.secure.yml --profile monitoring --profile container up -d --build
python scripts/check_phase.py 3
python scripts/check_phase.py 8
```

Grafana: http://localhost:3000, user `admin`, password = `GRAFANA_ADMIN_PASSWORD` in `.env`.

## Database roles (least privilege)

| Role | Used by | Can |
|---|---|---|
| `pp_admin` | setup scripts only | everything (superuser) |
| `pp_ingest` | Node-RED ingest flow | INSERT telemetry, predictions, rejected_messages; SELECT machines |
| `pp_api` | decision service | SELECT reference (not failures), telemetry, predictions, alerts; write alerts + governance tables |
| `pp_readonly` | Grafana, dashboard feeds | SELECT only |

## Resetting the database

Database passwords and the schema are applied only when the volume is first created.
To start from scratch (deletes all v2 data, not v1's):

```powershell
docker compose down -v
docker compose up -d
python scripts/load_reference.py
```
