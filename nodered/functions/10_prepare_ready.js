// PlantPulse v2 - Phase 4 - node "Prepare /ready" (D. HEALTH, every 30 s)
// GET /ready is open (no key needed): it reports the model version, database and reference data.
const base = env.get("PP_API_URL");
if (!base) {
    node.error("PP_API_URL not set - start Node-RED with scripts/start-nodered.ps1", msg);
    return null;
}
msg.url = base.replace(/\/$/, "") + "/ready";
msg.payload = "";
return msg;
