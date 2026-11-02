// PlantPulse v2 - Phase 4 - node "Edge: build + sign" (A. EDGE = simulated gateway)
// One CSV line in -> one signed MQTT message out (CLAUDE.md section 7).
//   body = JSON string {schema, asset_id, machine_id, seq, msg_id, event_time, sent_at, values, meta}
//   device_key = hex(HMAC-SHA256(PP_HMAC_MASTER, asset_id))  - one key per machine
//   sig = base64(HMAC-SHA256(device_key, body))              - signs the EXACT body string
//   envelope = {v: 2, kid: "hmac-sha256-v1", body, sig}
// seq counts up per machine and is kept in flow context (saved to disk), so the ingest side
// can spot replayed or out-of-order messages. sent_at = now, so stale messages can be spotted.
// "crypto" is loaded in the Setup -> Modules tab of this node.
const line = String(msg.payload || "").trim();
if (!line || line.startsWith("datetime")) {
    return null;                                  // header or empty line
}
const [dt, mid, volt, rotate, pressure, vibration, model, age] = line.split(",");
const machineId = parseInt(mid, 10);
const assetId = "M" + String(machineId).padStart(3, "0");

const seqs = flow.get("edge_seq") || {};
const seq = (seqs[assetId] || 0) + 1;
seqs[assetId] = seq;
flow.set("edge_seq", seqs);

const body = JSON.stringify({
    schema: "plantpulse.telemetry.v2",
    asset_id: assetId,
    machine_id: machineId,
    seq: seq,
    msg_id: assetId + "-" + seq,
    event_time: dt,
    sent_at: new Date().toISOString(),
    values: { volt: Number(volt), rotate: Number(rotate), pressure: Number(pressure), vibration: Number(vibration) },
    meta: { model: model, age: Number(age) }
});

const master = env.get("PP_HMAC_MASTER");
if (!master) {
    node.error("PP_HMAC_MASTER not set - start Node-RED with scripts/start-nodered.ps1", msg);
    return null;
}
const deviceKey = crypto.createHmac("sha256", master).update(assetId).digest("hex");
const sig = crypto.createHmac("sha256", deviceKey).update(body).digest("base64");

msg.topic = "plantpulse/site1/assembly/line1/" + assetId + "/telemetry";
msg.payload = JSON.stringify({ v: 2, kid: "hmac-sha256-v1", body: body, sig: sig });
node.status({ fill: "green", shape: "dot", text: assetId + " seq " + seq + " @ " + dt });
return msg;
