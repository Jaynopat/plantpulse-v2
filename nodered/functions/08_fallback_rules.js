// PlantPulse v2 - Phase 4 - node "Fallback: rules only" (B. INGEST, out3 of Assemble)
// Fail-safe when the decision service is down or refuses a request: the reading is still
// STORED (data_quality UNSCORED, so nothing is lost and it is clearly marked as not scored) and
// a simple local rule still runs (vibration above PP_FALLBACK_VIBRATION, default 60).
// Output 1: store (same 22 parameters as a normal record, scored = false).
// Output 2: a "DEGRADED" notice - at most one every 10 minutes (rate limited), and only for an
//           outage (connection error / 5xx / 429), not for a single rejected request.
const t = msg.telemetry;
const status = msg.statusCode;
const outage = typeof status !== "number" || status >= 500 || status === 429;
const limit = Number(env.get("PP_FALLBACK_VIBRATION") || 60);
const vib = t.values.vibration;
const ruleHit = typeof vib === "number" && vib > limit;
const eventTime = /(Z|[+-]\d\d:\d\d)$/.test(t.event_time) ? t.event_time : t.event_time + "Z";  // replay clock is UTC
const flags = ["API_UNAVAILABLE_" + String(status).replace(/[^A-Za-z0-9]/g, "")].concat(ruleHit ? ["RULE_VIBRATION"] : []);

const store = {
    telemetry: t,
    params: [eventTime, t.machine_id, t.values.volt, t.values.rotate, t.values.pressure, vib, t.msg_id,
             "UNSCORED", flags.join(","), false,
             null, null, null, null, null, null, null, null, null, null, null, null]
};

const c = (flow.get("fallback_count") || 0) + 1;
flow.set("fallback_count", c);
node.status({ fill: "red", shape: "dot", text: "DEGRADED: " + c + " readings stored unscored (" + status + ")" });
if (!outage) {
    node.warn("Decision service rejected " + t.msg_id + " (HTTP " + status + ") - stored unscored");
    return [store, null];
}

let notice = null;
const now = Date.now();
const last = flow.get("fallback_last_notice") || 0;
const to = env.get("PP_ALERT_TO");
if (now - last > 10 * 60 * 1000 && to) {
    flow.set("fallback_last_notice", now);
    notice = {
        to: to,
        topic: "[PlantPulse DEGRADED] decision service unavailable - rules-only mode",
        payload: [
            "The PlantPulse decision service is not answering (" + status + ").",
            "Readings are still being stored (marked UNSCORED) and the simple vibration rule",
            "(vibration > " + limit + ") is still checked locally.",
            "",
            "Last reading: " + "M" + String(t.machine_id).padStart(3, "0") + " at " + t.event_time +
                ", vibration " + vib + (ruleHit ? "  <-- ABOVE RULE LIMIT" : ""),
            "",
            "Restart the API: uvicorn api.app:app --host 127.0.0.1 --port 8000",
            "You will get at most one of these notices every 10 minutes."
        ].join("\n")
    };
}
return [store, notice];
