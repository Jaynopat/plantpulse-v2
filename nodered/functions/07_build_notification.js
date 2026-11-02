// PlantPulse v2 - Phase 4 - node "Build notification" (B. INGEST, out2 of Assemble)
// Builds the alert e-mail. Only reached when the decision service says notify (a NEW alert or
// an ESCALATION) - so one e-mail per problem, not one per reading (v1 sent duplicates).
// The confirm / dismiss links are signed by the API; clicking one only OPENS a page, and the
// technician must press the button (so e-mail link scanners cannot confirm/dismiss by accident).
const r = msg.payload;
const a = msg.alert;
const to = env.get("PP_ALERT_TO");
if (!to) {
    node.warn("PP_ALERT_TO not set in config/nodered.env - no e-mail sent");
    return null;
}
const asset = "M" + String(r.machine_id).padStart(3, "0");
const drivers = (r.top_drivers || []).map(d => "  - " + d.feature + " = " + d.value + " (impact +" + d.impact + ")");
const lines = [
    "PlantPulse v2 alert - " + a.severity + " (" + a.action + ")",
    "",
    "Machine:        " + asset,
    "Component:      " + a.component,
    "Failure risk:   " + (r.failure_risk === null ? "-" : r.failure_risk.toFixed(3)) + " (peak " + a.peak_risk + ")",
    "Event time:     " + r.event_time + " (replay clock)",
    "Model version:  " + r.model_version,
    "",
    "Why:",
    ...(r.reasons || []).map(x => "  - " + x),
    "",
    "Top drivers:",
    ...(drivers.length ? drivers : ["  (none)"]),
    "",
    "Was this a real problem?",
    "  Confirm: " + a.confirm_url,
    "  Dismiss (false alarm): " + a.dismiss_url,
    "",
    "Each link opens a page; nothing changes until you press the button on it."
];
msg.to = to;
msg.topic = "[PlantPulse " + a.severity + "] " + asset + " " + a.component + " - alert " + a.action;
msg.payload = lines.join("\n");
node.status({ fill: "red", shape: "dot", text: asset + " " + a.severity + " e-mail @ " + new Date().toLocaleTimeString() });
return msg;
