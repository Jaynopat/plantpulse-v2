// PlantPulse v2 - Phase 4 - node "Decision service status" (D. HEALTH)
// Shows the decision service state on this node: green = ready + model version,
// yellow = running but degraded (no reference data / DB), red = not reachable.
const r = msg.payload;
if (msg.statusCode === 200 && r && r.model_version) {
    const ok = r.status === "ready" && r.db;
    node.status({ fill: ok ? "green" : "yellow", shape: "dot",
                  text: "model " + r.model_version + (ok ? "" : " (degraded: db " + r.db + ")") });
    flow.set("model_version", r.model_version);
} else {
    node.status({ fill: "red", shape: "ring", text: "decision service DOWN (" + msg.statusCode + ")" });
}
return null;
