// PlantPulse v2 - Phase 4 - node "Prepare Power Automate" (OPTIONAL, disabled by default)
// Sends the same alert to a Power Automate "When an HTTP request is received" flow, e.g. to
// post in Teams or create a SharePoint list item. Enable this node and the HTTP node after it,
// and set PP_POWER_AUTOMATE_URL in config/nodered.env (the URL contains a secret signature).
const url = env.get("PP_POWER_AUTOMATE_URL");
if (!url) {
    node.warn("PP_POWER_AUTOMATE_URL not set - Power Automate skipped");
    return null;
}
msg.url = url;
msg.headers = { "Content-Type": "application/json" };
msg.payload = { subject: msg.topic, body: msg.payload, sent_at: new Date().toISOString() };
return msg;
