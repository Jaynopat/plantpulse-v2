#!/bin/bash
# PlantPulse v2 least-privilege database roles (CLAUDE.md section 7). Phase 1.
# Runs once, automatically, after 001_schema.sql when the TimescaleDB volume is first created.
# Passwords come from environment variables (set from .env by docker-compose.yml) and are
# passed to psql as variables - they are never written into this file.
#
#   pp_ingest   (Node-RED ingest flow) INSERT telemetry, predictions, rejected_messages; SELECT machines
#   pp_api      (decision service)     SELECT reference (NOT failures), telemetry, predictions, alerts,
#                                      audit_log (warm start needs the last reset time);
#                                      INSERT/UPDATE alerts; INSERT alert_feedback, audit_log, drift_metrics
#   pp_readonly (Grafana, dashboards)  SELECT on every table, nothing else
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v db="$POSTGRES_DB" \
     -v ingest_pw="$PP_INGEST_PASSWORD" \
     -v api_pw="$PP_API_PASSWORD" \
     -v ro_pw="$PP_READONLY_PASSWORD" <<'SQL'
-- Nobody gets anything by default.
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;

CREATE ROLE pp_ingest   LOGIN PASSWORD :'ingest_pw';
CREATE ROLE pp_api      LOGIN PASSWORD :'api_pw';
CREATE ROLE pp_readonly LOGIN PASSWORD :'ro_pw';

GRANT CONNECT ON DATABASE :"db" TO pp_ingest, pp_api, pp_readonly;
GRANT USAGE ON SCHEMA public TO pp_ingest, pp_api, pp_readonly;

-- pp_ingest: write the stream, read machine metadata. Cannot read alerts, telemetry back, etc.
GRANT INSERT ON telemetry, predictions, rejected_messages TO pp_ingest;
GRANT USAGE ON SEQUENCE rejected_messages_id_seq TO pp_ingest;
GRANT SELECT ON machines TO pp_ingest;

-- pp_api: read what it needs to score and warm-start; manage alerts; write governance records.
-- No SELECT on failures: the model must never see ground truth at serving time.
-- audit_log SELECT: warm start resumes the current replay session (readings since the last
-- /admin/reset), otherwise rows from earlier replays of the same 2015 period look 'newer'.
GRANT SELECT ON machines, maintenance, errors, telemetry, predictions, alerts, audit_log TO pp_api;
GRANT INSERT, UPDATE ON alerts TO pp_api;
GRANT INSERT ON alert_feedback, audit_log, drift_metrics TO pp_api;
GRANT USAGE ON SEQUENCE alert_feedback_id_seq, audit_log_id_seq TO pp_api;

-- pp_readonly: read everything (Grafana + Node-RED dashboard feeds), write nothing.
GRANT SELECT ON ALL TABLES IN SCHEMA public TO pp_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO pp_readonly;
SQL

echo "PlantPulse v2 roles created: pp_ingest, pp_api, pp_readonly"
