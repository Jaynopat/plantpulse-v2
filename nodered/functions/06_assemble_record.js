// PlantPulse v2 - Phase 4 - node "Assemble record v2" (B. INGEST)
// Takes the /score response and routes it (3 outputs):
//   out1: msg.params = the 22 values for the store SQL (order below) + msg.ui for the dashboard
//   out2: a notification message, ONLY when the alert lifecycle says notify (open / escalate)
//   out3: the API failed (down, timeout, 4xx/5xx) -> "Fallback: rules only"
// The API key was in msg.headers: delete it so it is never stored, logged or forwarded.
// params order (CLAUDE.md section 8): event_time, machine_id, volt, rotate, pressure, vibration,
//   msg_id, dq_status, dq_flags (comma-joined), scored, failure_risk, predicted_component,
//   risk_comp1..4, severity, vibration_z, is_anomaly, model_version, top_drivers JSON, features JSON
delete msg.headers;
const t = msg.telemetry;
const r = msg.payload;

if (msg.statusCode !== 200 || !r || typeof r !== "object" || !r.data_quality) {
    msg.fallback = { reason: "API " + msg.statusCode };
    node.status({ fill: "red", shape: "ring", text: "API unavailable (" + msg.statusCode + ") -> fallback" });
    return [null, null, msg];
}

const risk = r.risk || {};
msg.params = [
    r.event_time,
    r.machine_id,
    t.values.volt,
    t.values.rotate,
    t.values.pressure,
    t.values.vibration,
    r.msg_id,
    r.data_quality.status,
    (r.data_quality.flags || []).join(","),
    r.scored,
    r.failure_risk,
    r.predicted_component,
    risk.comp1 === undefined ? null : risk.comp1,
    risk.comp2 === undefined ? null : risk.comp2,
    risk.comp3 === undefined ? null : risk.comp3,
    risk.comp4 === undefined ? null : risk.comp4,
    r.severity,
    r.anomaly ? r.anomaly.vibration_z : null,
    r.anomaly ? r.anomaly.flag : false,
    r.model_version,
    JSON.stringify(r.top_drivers || []),
    JSON.stringify(r.features || {})
];

// Same field names as v1, so the existing Dashboard 2.0 widgets can be rewired unchanged.
msg.ui = {
    machine_id: r.machine_id,
    event_time: r.event_time,
    vibration: t.values.vibration,
    risk: r.failure_risk,
    component: r.predicted_component,
    z: r.anomaly ? r.anomaly.vibration_z : null,
    is_anomaly: r.anomaly ? r.anomaly.flag : false,
    severity: r.severity,
    data_quality: r.data_quality.status
};

const colour = { CRITICAL: "red", WARNING: "yellow", INFO: "blue", NONE: "green" }[r.severity] || "grey";
node.status({ fill: colour, shape: "dot",
              text: "M" + String(r.machine_id).padStart(3, "0") + " " + r.severity + " risk " +
                    (r.failure_risk === null ? "-" : r.failure_risk.toFixed(3)) + " " + r.data_quality.status });

let notify = null;
if (r.alert && r.alert.notify) {
    notify = { payload: r, alert: r.alert };
}
return [msg, notify, null];
