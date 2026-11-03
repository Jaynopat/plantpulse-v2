// PlantPulse v2 - Phase 4 - node "Prepare reset" (A. EDGE, start of a replay)
// Output 1: {reset: true} to the "5 msg/s" node, which EMPTIES its queue (Phase 7 fix: before, every
//           click on Start replay added another full copy of the CSV behind the old one, so the 2015
//           clock jumped backwards when the next copy started).
// Output 2: POST /admin/reset so the decision service forgets history, duplicates and alerts
//           from the previous replay. Needs the ADMIN key (header X-Admin-Key), read from the
//           environment (config/nodered.env) - never stored in the flow file.
const base = env.get("PP_API_URL");
const adminKey = env.get("PP_ADMIN_KEY");
if (!base || !adminKey) {
    node.error("PP_API_URL / PP_ADMIN_KEY not set - start Node-RED with scripts/start-nodered.ps1", msg);
    return null;
}
msg.url = base.replace(/\/$/, "") + "/admin/reset";
msg.headers = { "X-Admin-Key": adminKey };
msg.payload = "";
node.status({ fill: "blue", shape: "dot", text: "replay queue cleared, resetting decision service" });
return [{ reset: true }, msg];
