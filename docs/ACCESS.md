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
| **Grafana** (web) | 1 | http://localhost:3000 | `admin` | `GRAFANA_ADMIN_PASSWORD` | Phase 6: Dashboards -> folder **PlantPulse** -> **PlantPulse v2** (time range 25 Oct 2015 - 1 Jan 2016) |
| Grafana -> TimescaleDB datasource | 6 | `timescaledb:5432` (inside Docker) | `pp_readonly` | `PP_READONLY_PASSWORD` (passed to the container, not in the file) | Provisioned, read-only role |
| **Prometheus** (web) | 6 | http://localhost:9090 (Status -> Targets) | none | none | Only with `--profile monitoring`; scrapes the API with `PP_METRICS_TOKEN` (copied to git-ignored `monitoring/metrics_token`) |
| **TimescaleDB** (superuser) | 1 | host `127.0.0.1`, port `5432`, database `plantpulse` | `pp_admin` | `POSTGRES_PASSWORD` | Setup scripts only (load_reference, check_phase) |
| TimescaleDB (ingest) | 1 | same | `pp_ingest` | `PP_INGEST_PASSWORD` | Node-RED writes the stream with this |
| TimescaleDB (API) | 1 | same | `pp_api` | `PP_API_PASSWORD` | Decision service (Phase 3) |
| TimescaleDB (read-only) | 1 | same | `pp_readonly` | `PP_READONLY_PASSWORD` | Grafana + dashboard feeds; safe for browsing data |
| HiveMQ, plain (Phases 1-4 only) | 1 | `127.0.0.1:1883` | none | none | Closed from Phase 5 (only open if started without the secure file) |
| **HiveMQ, secured** (MQTT over TLS) | 5 | `127.0.0.1:8883`, TLS 1.3/1.2, CA certificate `broker/certs/ca.crt` | `edge-gw` (publish only) | `PP_MQTT_EDGE_PASSWORD` | Typed into Node-RED broker node "HiveMQ v2 - edge identity" |
| HiveMQ, secured (ingest) | 5 | same | `ingest` (subscribe only) | `PP_MQTT_INGEST_PASSWORD` | Typed into Node-RED broker node "HiveMQ v2 - ingest identity" |
| HiveMQ keystore | 5 | `broker/certs/broker.p12` (used by HiveMQ only) | - | `PP_BROKER_KEYSTORE_PASSWORD` | Written into git-ignored `broker/conf/config.xml` by `gen_certs.py` |
| **Decision service API** (docs page) | 3 | http://localhost:8000/docs | none | none (viewing the docs is open) | Interactive API documentation |
| API: scoring + open alerts | 3 | `POST /score`, `GET /alerts/open` | header `X-API-Key` | `PP_API_KEY` | Node-RED uses this |
| API: admin | 3 | `POST /admin/reset`, `POST /admin/reload-model` | header `X-Admin-Key` | `PP_ADMIN_KEY` | API key does NOT work here |
| API: metrics | 3 | http://localhost:8000/metrics | header `Authorization: Bearer <token>` | `PP_METRICS_TOKEN` | Prometheus (Phase 6) |
| API: health / ready | 3 | http://localhost:8000/health, http://localhost:8000/ready | none | none | Open on purpose (monitoring) |
| API: feedback links | 3 | `/feedback/<alert_id>?action=...&token=...` | signed link in the alert e-mail | signed with `PP_FEEDBACK_KEY` | The link only shows a page; the button confirms |

| **Node-RED v2 editor** | 4 | http://localhost:1880 | `admin` | `NODE_RED_ADMIN_PASSWORD` (in `.env`) | Separate v2 instance (`nodered/userdir`); v1's Node-RED is untouched |
| **Node-RED v2 dashboard** | 4 | http://localhost:1880/dashboard | none | none | Local only (127.0.0.1) |
| E-mail node (SMTP) | 4 | inside the "Email alert v2" node | `PP_SMTP_USER` (in `config/nodered.env`) | `PP_SMTP_PASSWORD` (in `config/nodered.env`) | Typed into the node once; stored encrypted with `NODE_RED_CREDENTIAL_SECRET` |

**Start Node-RED v2** (stop v1's Node-RED first - both use port 1880):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start-nodered.ps1
```

**Switch back to v1:** stop v2 Node-RED (Ctrl+C) and uvicorn, `docker compose stop` in `plantpulse_v2`,
`docker compose start` in `C:\Users\User\plantpulse`, then run plain `node-red`.

**Start the secured broker (Phase 5)** - from the `plantpulse_v2` folder:

```powershell
python scripts/gen_certs.py                                   # once (keeps the CA on re-runs)
docker compose -f docker-compose.yml -f docker-compose.secure.yml up -d
```

Back to plain 1883 (Phases 1-4 behaviour): `docker compose up -d` (and `PP_MQTT_PORT=1883` + TLS off in Node-RED).
`broker/certs/ca.key` is the private CA key: never share it; `ca.crt` is public (clients need it).

**Start everything incl. monitoring (Phase 6)** - always BOTH compose files, otherwise HiveMQ goes back
to plain 1883:

```powershell
docker compose -f docker-compose.yml -f docker-compose.secure.yml --profile monitoring up -d
python scripts/drift_report.py        # after a replay: writes drift_metrics (Grafana "Feature drift")
```

**Run the API in Docker instead (Phase 8)** - stop local uvicorn first (both use 127.0.0.1:8000):

```powershell
docker compose -f docker-compose.yml -f docker-compose.secure.yml --profile monitoring --profile container up -d --build
docker logs pp2-api --tail 20          # "Model verified and loaded ..." + "Application startup complete"
docker stop pp2-api                    # back to local uvicorn (below)
```

The container gets only the 10 variables the API needs (listed in docker-compose.yml), runs as uid 10001
with a read-only filesystem; same URL, same keys as below.

**Start the API locally** (keep this terminal open while Node-RED runs):

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn api.app:app --host 127.0.0.1 --port 8000
```

**Try a protected endpoint from PowerShell** (reads the key from `.env` without printing it):

```powershell
$k = (Select-String -Path .env -Pattern '^PP_API_KEY=(.*)$').Matches[0].Groups[1].Value
Invoke-RestMethod http://127.0.0.1:8000/alerts/open -Headers @{"X-API-Key" = $k}
```

To try `/score` on the `/docs` page, the page needs the key: it is easier to use the PowerShell
example above or `python scripts/check_phase.py 3`.

**Phase 2 (no new logins):** model files are signed with `PP_MODEL_SIGNING_KEY` from `.env`.
Without it, `python -m ml.train_v2`, `ml.promote` and `scripts/verify_model.py` stop with a clear
message. If this key changes, existing models no longer verify and must be retrained.

Connecting to the database with a tool such as pgAdmin or DBeaver: use the host/port/database
above, user `pp_readonly`, password from `PP_READONLY_PASSWORD`.

## Coming in later phases (filled in when built)

| Service | Phase | Link / host | Credential |
|---|---|---|---|

## v1 (fallback, separate folder)

v1 uses the same ports, so only one stack runs at a time. v1 Grafana was `admin` / `admin` and
its database `plantpulse` / `plantpulse`. To switch back: `docker compose stop` in `plantpulse_v2`,
then `docker compose start` in `C:\Users\User\plantpulse`.
