// PlantPulse v2 - Phase 4 - node "to gauge" (E. DASHBOARD FEEDS)
// The fleet-risk query returns [{risk: 0.123}]: the highest LATEST risk across machines.
// (v1's gauge used now() against 2015 timestamps and always showed 0; v2 uses the newest
// prediction per machine instead.) Output: a plain number 0..1 for a Dashboard 2.0 gauge.
const rows = Array.isArray(msg.payload) ? msg.payload : [];
const v = rows.length ? Number(rows[0].risk) : 0;
msg.payload = isFinite(v) ? Math.round(v * 1000) / 1000 : 0;
return msg;
