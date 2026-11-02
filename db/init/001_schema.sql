-- PlantPulse v2 database schema (CLAUDE.md section 8). Phase 1.
-- Runs once, automatically, when the TimescaleDB volume is first created.
-- Roles and permissions are created afterwards by 002_roles.sh.
--
-- No retention policy on purpose: the replay streams 2015 event timestamps, and a
-- retention policy (e.g. "drop chunks older than 30 days") would delete them immediately.

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ---------------------------------------------------------------- reference data
-- Loaded by scripts/load_reference.py from the Azure PdM CSVs.
CREATE TABLE machines (
    machine_id  int PRIMARY KEY,
    model       text NOT NULL,
    age         int  NOT NULL
);

CREATE TABLE maintenance (
    event_time  timestamptz NOT NULL,
    machine_id  int  NOT NULL REFERENCES machines (machine_id),
    comp        text NOT NULL
);
CREATE INDEX maintenance_machine_time_idx ON maintenance (machine_id, event_time);

CREATE TABLE errors (
    event_time  timestamptz NOT NULL,
    machine_id  int  NOT NULL REFERENCES machines (machine_id),
    error_id    text NOT NULL
);
CREATE INDEX errors_machine_time_idx ON errors (machine_id, event_time);

-- Failures are ground truth: used for evaluation and Grafana ONLY, never read by the API
-- (pp_api has no SELECT on this table - see 002_roles.sh).
CREATE TABLE failures (
    event_time  timestamptz NOT NULL,
    machine_id  int  NOT NULL REFERENCES machines (machine_id),
    failure     text NOT NULL
);
CREATE INDEX failures_machine_time_idx ON failures (machine_id, event_time);

-- ---------------------------------------------------------------- streaming data (hypertables)
-- No foreign key to machines: a reading from an unknown machine must still be stored
-- (the decision service flags it SUSPECT instead of the insert failing).
CREATE TABLE telemetry (
    event_time     timestamptz NOT NULL,
    machine_id     int NOT NULL,
    volt           float8,
    rotate         float8,
    pressure       float8,
    vibration      float8,
    msg_id         text,
    data_quality   text CHECK (data_quality IN ('OK', 'SUSPECT', 'BAD', 'UNSCORED')),
    quality_flags  text,
    ingested_at    timestamptz NOT NULL DEFAULT now()
);
SELECT create_hypertable('telemetry', by_range('event_time', INTERVAL '7 days'));
CREATE INDEX telemetry_machine_time_idx ON telemetry (machine_id, event_time DESC);

CREATE TABLE predictions (
    event_time           timestamptz NOT NULL,
    machine_id           int NOT NULL,
    failure_risk         float8,
    predicted_component  text,
    risk_comp1           float8,
    risk_comp2           float8,
    risk_comp3           float8,
    risk_comp4           float8,
    severity             text CHECK (severity IN ('NONE', 'INFO', 'WARNING', 'CRITICAL')),
    vibration_z          float8,
    is_anomaly           boolean,
    data_quality         text CHECK (data_quality IN ('OK', 'SUSPECT', 'BAD', 'UNSCORED')),
    model_version        text,
    top_drivers          jsonb,
    features             jsonb,
    msg_id               text,
    ingested_at          timestamptz NOT NULL DEFAULT now()
);
SELECT create_hypertable('predictions', by_range('event_time', INTERVAL '7 days'));
CREATE INDEX predictions_machine_time_idx ON predictions (machine_id, event_time DESC);

-- ---------------------------------------------------------------- decisions / governance
CREATE TABLE alerts (
    alert_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    machine_id     int  NOT NULL,
    component      text,
    severity       text CHECK (severity IN ('INFO', 'WARNING', 'CRITICAL')),
    status         text NOT NULL CHECK (status IN ('open', 'confirmed', 'closed')),
    opened_at      timestamptz,   -- event time (2015) when the alert opened
    closed_at      timestamptz,
    peak_risk      float8,
    model_version  text,
    reason         text,
    last_event     timestamptz,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
-- "One open alert per machine" enforced by the database itself, not just by code.
CREATE UNIQUE INDEX alerts_one_open_per_machine
    ON alerts (machine_id) WHERE status IN ('open', 'confirmed');

CREATE TABLE alert_feedback (
    id          bigserial PRIMARY KEY,
    alert_id    uuid NOT NULL REFERENCES alerts (alert_id),
    action      text NOT NULL CHECK (action IN ('confirm', 'dismiss')),
    actor       text,
    comment     text,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Messages the ingest flow refused (bad signature, replay, ...) - evidence for the report.
CREATE TABLE rejected_messages (
    id           bigserial PRIMARY KEY,
    received_at  timestamptz NOT NULL DEFAULT now(),
    topic        text,
    asset_id     text,
    msg_id       text,
    reason       text NOT NULL,
    detail       text
);
CREATE INDEX rejected_messages_received_idx ON rejected_messages (received_at DESC);

CREATE TABLE audit_log (
    id      bigserial PRIMARY KEY,
    at      timestamptz NOT NULL DEFAULT now(),
    actor   text,
    action  text NOT NULL,
    detail  jsonb
);

CREATE TABLE drift_metrics (
    computed_at    timestamptz NOT NULL DEFAULT now(),
    model_version  text,
    feature        text NOT NULL,
    psi            float8,
    status         text
);
