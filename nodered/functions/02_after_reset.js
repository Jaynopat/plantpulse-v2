// PlantPulse v2 - Phase 4 - node "After reset: open replay file" (A. EDGE)
// Runs after POST /admin/reset. Removes the admin key from the message, stops if the reset
// failed (e.g. uvicorn not running), then tells the file node which CSV to read
// (PP_REPLAY_FILE = data/telemetry_replay.csv, built by python -m ml.prep_data_v2).
delete msg.headers;   // the admin key must not travel any further
if (msg.statusCode !== 200) {
    node.status({ fill: "red", shape: "ring", text: "reset failed: " + msg.statusCode });
    node.error("Reset failed (HTTP " + msg.statusCode + ") - is uvicorn running?", msg);
    return null;
}
const file = env.get("PP_REPLAY_FILE");
if (!file) {
    node.error("PP_REPLAY_FILE not set - run python scripts/gen_secrets.py", msg);
    return null;
}
msg.filename = file;
msg.payload = "";
node.status({ fill: "green", shape: "dot", text: "replay started " + new Date().toLocaleTimeString() });
return msg;
