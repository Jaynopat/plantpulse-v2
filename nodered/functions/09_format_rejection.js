// PlantPulse v2 - Phase 4 - node "Format rejection" (B. INGEST, out2 of Ingest verify)
// Records every refused MQTT message in rejected_messages (evidence for the security chapter).
// Everything here may come from an attacker, so text is cut to a safe length; the SQL uses
// parameters ($1..$5), never string concatenation, so it cannot inject SQL.
const j = msg.reject || {};
const cut = (s, n) => (s === null || s === undefined) ? null : String(s).slice(0, n);
msg.params = [cut(j.topic, 200), cut(j.asset_id, 32), cut(j.msg_id, 64), cut(j.reason, 40), cut(j.detail, 200)];
node.status({ fill: "yellow", shape: "ring", text: j.reason + " @ " + new Date().toLocaleTimeString() });
return msg;
