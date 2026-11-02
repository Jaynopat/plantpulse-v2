// PlantPulse v2 - Phase 4 - node "Ingest: verify + replay guard" (B. INGEST)
// Every MQTT message is checked IN THIS ORDER; the first failure rejects it with a reason code
// (CLAUDE.md section 7). Output 1 = accepted (msg.telemetry = parsed body),
// output 2 = rejected (msg.reject = {reason, detail, topic, asset_id, msg_id}).
//   MALFORMED_ENVELOPE      not JSON / missing body or sig / body > 4096 chars / wrong v or kid
//   BAD_TOPIC               not plantpulse/<site>/<area>/<line>/<asset>/telemetry (6 levels)
//   BAD_ASSET_ID            topic asset is not M + 3 digits
//   BAD_SIGNATURE           HMAC does not match (key derived from the TOPIC asset; constant-time compare)
//   MALFORMED_BODY          body is not JSON
//   TOPIC_ASSET_MISMATCH    body claims a different asset than the topic
//   BAD_SCHEMA              wrong schema name / field types
//   STALE_OR_FUTURE         |now - sent_at| > PP_MAX_SKEW_S (default 300 s)
//   REPLAY_OR_OUT_OF_ORDER  seq <= last accepted seq for this asset
//   SEQ_JUMP                seq > last + PP_MAX_SEQ_JUMP (default 1000) - stops a stolen key
//                           locking the real device out by jumping seq far ahead
// "crypto" is loaded in the Setup -> Modules tab of this node.
const MAX_SKEW_MS = Number(env.get("PP_MAX_SKEW_S") || 300) * 1000;
const MAX_JUMP = Number(env.get("PP_MAX_SEQ_JUMP") || 1000);

function count(key) {
    const c = flow.get("ingest_counts") || { accepted: 0, rejected: 0 };
    c[key] += 1;
    flow.set("ingest_counts", c);
    node.status({ fill: key === "accepted" ? "green" : "yellow", shape: "dot",
                  text: "accepted " + c.accepted + " / rejected " + c.rejected });
}

function reject(reason, detail, assetId, msgId) {
    msg.reject = { reason: reason, detail: detail, topic: String(msg.topic || ""),
                   asset_id: assetId || null, msg_id: msgId || null };
    count("rejected");
    return [null, msg];
}

// 1. envelope
let envelope;
try {
    envelope = typeof msg.payload === "string" ? JSON.parse(msg.payload) : msg.payload;
} catch (e) {
    return reject("MALFORMED_ENVELOPE", "payload is not JSON");
}
if (!envelope || typeof envelope.body !== "string" || typeof envelope.sig !== "string") {
    return reject("MALFORMED_ENVELOPE", "missing body or sig");
}
if (envelope.body.length > 4096) {
    return reject("MALFORMED_ENVELOPE", "body longer than 4096 characters");
}
if (envelope.v !== 2 || envelope.kid !== "hmac-sha256-v1") {
    return reject("MALFORMED_ENVELOPE", "unsupported envelope version or key id");
}

// 2. topic + asset
const parts = String(msg.topic || "").split("/");
if (parts.length !== 6 || parts[0] !== "plantpulse" || parts[5] !== "telemetry") {
    return reject("BAD_TOPIC", "unexpected topic structure");
}
const assetId = parts[4];
if (!/^M\d{3}$/.test(assetId)) {
    return reject("BAD_ASSET_ID", "asset id in topic is not M + 3 digits");
}

// 3. signature - key derived from the asset in the TOPIC
const master = env.get("PP_HMAC_MASTER");
if (!master) {
    node.error("PP_HMAC_MASTER not set - start Node-RED with scripts/start-nodered.ps1");
    return null;
}
const deviceKey = crypto.createHmac("sha256", master).update(assetId).digest("hex");
const expected = crypto.createHmac("sha256", deviceKey).update(envelope.body).digest();
const given = /^[A-Za-z0-9+/]+={0,2}$/.test(envelope.sig) ? Buffer.from(envelope.sig, "base64") : Buffer.alloc(0);
if (given.length !== expected.length || !crypto.timingSafeEqual(given, expected)) {
    return reject("BAD_SIGNATURE", "HMAC does not match", assetId);
}

// 4. body
let b;
try {
    b = JSON.parse(envelope.body);
} catch (e) {
    return reject("MALFORMED_BODY", "body is not JSON", assetId);
}
if (b.asset_id !== assetId) {
    return reject("TOPIC_ASSET_MISMATCH", "body asset " + String(b.asset_id).slice(0, 32) + " != topic asset", assetId);
}
const v = b.values || {};
const schemaOk = b.schema === "plantpulse.telemetry.v2"
    && Number.isInteger(b.machine_id) && "M" + String(b.machine_id).padStart(3, "0") === assetId
    && Number.isInteger(b.seq) && b.seq > 0
    && typeof b.msg_id === "string" && /^[A-Za-z0-9_.:-]{1,64}$/.test(b.msg_id)
    && typeof b.event_time === "string" && typeof b.sent_at === "string"
    && ["volt", "rotate", "pressure", "vibration"].every(k => k in v && (v[k] === null || typeof v[k] === "number"));
if (!schemaOk) {
    return reject("BAD_SCHEMA", "body does not match plantpulse.telemetry.v2", assetId, typeof b.msg_id === "string" ? b.msg_id.slice(0, 64) : null);
}

// 5. freshness
const sentMs = Date.parse(b.sent_at);
if (isNaN(sentMs) || Math.abs(Date.now() - sentMs) > MAX_SKEW_MS) {
    return reject("STALE_OR_FUTURE", "sent_at " + String(b.sent_at).slice(0, 40), assetId, b.msg_id);
}

// 6. replay guard
const lastSeqs = flow.get("ingest_last_seq") || {};
const last = lastSeqs[assetId];
if (last !== undefined && b.seq <= last) {
    return reject("REPLAY_OR_OUT_OF_ORDER", "seq " + b.seq + " <= last " + last, assetId, b.msg_id);
}
if (last !== undefined && b.seq > last + MAX_JUMP) {
    return reject("SEQ_JUMP", "seq " + b.seq + " > last " + last + " + " + MAX_JUMP, assetId, b.msg_id);
}
lastSeqs[assetId] = b.seq;
flow.set("ingest_last_seq", lastSeqs);

msg.telemetry = b;
count("accepted");
return [msg, null];
