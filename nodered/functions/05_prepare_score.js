// PlantPulse v2 - Phase 4 - node "Prepare /score" (B. INGEST)
// Builds the POST /score request from an ACCEPTED (verified) message. Sends exactly the fields
// the API allows (it rejects any extra field with 422). The API key goes in the X-API-Key header.
const t = msg.telemetry;
const base = env.get("PP_API_URL");
const apiKey = env.get("PP_API_KEY");
if (!base || !apiKey) {
    node.error("PP_API_URL / PP_API_KEY not set - start Node-RED with scripts/start-nodered.ps1", msg);
    return null;
}
msg.url = base.replace(/\/$/, "") + "/score";
msg.headers = { "X-API-Key": apiKey, "Content-Type": "application/json" };
msg.payload = {
    asset_id: t.asset_id,
    machine_id: t.machine_id,
    msg_id: t.msg_id,
    event_time: t.event_time,
    values: { volt: t.values.volt, rotate: t.values.rotate, pressure: t.values.pressure, vibration: t.values.vibration }
};
return msg;
