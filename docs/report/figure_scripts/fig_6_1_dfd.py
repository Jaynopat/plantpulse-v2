"""Draw the threat-modelling data-flow diagram (DFD) for chapter 6 and save its numbered flows.

Thesis figure: fig_6_1_dfd.png (external entities, processes, data stores, numbered data flows F1..F16 and
trust boundaries TB1..TB5). Also writes docs/report/data/dfd_flows.json (id, from, to, data,
protocol / auth, trust boundary crossed) so the security chapter can reference the flows by number.
Report material (thesis), not part of the running system.

Based on: docs/architecture.mmd; nodered/functions/03_edge_build_sign.js and 04_ingest_verify.js
(envelope, seq in flow context, 10 checks); 05_prepare_score.js (X-API-Key); 06_assemble_record.js
(INSERT CTE as pp_ingest); 07_build_notification.js; nodered/plantpulse_v2_flows.json (e-mail node:
secure/TLS, BASIC auth from ${PP_SMTP_*}); nodered/settings_snippet.js (contextStorage localfilesystem);
plantpulse/db.py + db/init/002_roles.sh (roles); plantpulse/model.py + security.py (signed manifest);
api/app.py (endpoints, /feedback GET page + POST); docker-compose*.yml (127.0.0.1 bindings, TLS 8883);
experiments/results/attack_spoof_*.csv (attack IDs). Drawn with matplotlib patches because no Mermaid
renderer was available.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_6_1_dfd.py
"""

from __future__ import annotations

import json

from matplotlib.patches import Circle

from _diagram import LIGHT, arrow
from _style import BAD, BLUE, DATA, GREY, INK, MUTED, NAVY, ORANGE, plt, save

FLOWS = [
    ("F1", "Edge gateway", "HiveMQ broker", "signed telemetry envelope {v, kid, body, sig}; body has seq, msg_id, "
     "event_time, sent_at, 4 sensor values", "MQTT over TLS 1.2/1.3 (port 8883, private CA); user edge-gw, RBAC "
     "PUBLISH-only on plantpulse/+/+/+/+/telemetry; HMAC-SHA256 per-device signature", "TB1"),
    ("F2", "HiveMQ broker", "Ingest verify (Node-RED B)", "the same envelope, delivered to the subscriber",
     "MQTT over TLS; user ingest, RBAC SUBSCRIBE-only", "TB2"),
    ("F3", "Ingest verify (Node-RED B)", "Flow context on disk", "last accepted seq per asset (ingest_last_seq), "
     "read and written for the replay / seq-jump guard", "Node-RED contextStorage localfilesystem (local file, "
     "OS file permissions)", None),
    ("F4", "Edge gateway", "Flow context on disk", "next seq per asset (edge_seq)", "same Node-RED process and "
     "context store in the prototype", None),
    ("F5", "Ingest verify (Node-RED B)", "Decision service (FastAPI)", "accepted reading: asset_id, machine_id, "
     "msg_id, event_time, values", "HTTP POST /score on 127.0.0.1:8000; X-API-Key (hmac.compare_digest); token-bucket "
     "rate limit; Pydantic extra=forbid", None),
    ("F6", "Decision service (FastAPI)", "Ingest verify (Node-RED B)", "decision JSON: data_quality, risks, severity,"
     " top_drivers, alert with signed confirm/dismiss URLs", "HTTP response; msg.headers deleted afterwards", None),
    ("F7", "Ingest verify (Node-RED B)", "TimescaleDB", "one INSERT CTE telemetry + prediction (22 typed params); "
     "rejected_messages rows", "PostgreSQL on 127.0.0.1:5432; role pp_ingest (INSERT only, no SELECT on alerts)",
     "TB4"),
    ("F8", "Decision service (FastAPI)", "TimescaleDB", "reads reference data, warm-start telemetry, open alerts; "
     "writes alerts, alert_feedback, audit_log", "PostgreSQL; role pp_api (no access to failures, no DELETE)", "TB4"),
    ("F9", "Model bundle (models/<version>)", "Decision service (FastAPI)", "comp1..4.txt, calibration.json, "
     "metadata.json, manifest.json", "file read at startup / reload; SHA-256 of every file + HMAC-SHA256 manifest "
     "signature (PP_MODEL_SIGNING_KEY); no pickle", "TB5"),
    ("F10", "Ingest verify (Node-RED B)", "Technician", "alert e-mail: machine, component, risk, reasons, drivers, "
     "confirm / dismiss links", "SMTP with TLS (e-mail node secure + tls), BASIC auth, credentials stored "
     "encrypted by Node-RED", "TB3"),
    ("F11", "Technician", "Decision service (FastAPI)", "GET /feedback/{alert_id}?action=&token= (shows a page only)",
     "HTTP; token = HMAC(PP_FEEDBACK_KEY, 'alert_id:action')[:40]", "TB3"),
    ("F12", "Technician", "Decision service (FastAPI)", "POST /feedback form (alert_id, action, token)",
     "HTTP form post; same HMAC token checked with compare_digest", "TB3"),
    ("F13", "TimescaleDB", "Grafana", "dashboard queries (risk, vibration, alerts, rejections, drift, warn-in-time)",
     "PostgreSQL; role pp_readonly (SELECT only)", "TB4"),
    ("F14", "Technician", "Grafana", "dashboard view in a browser", "HTTP on 127.0.0.1:3000; Grafana login", "TB3"),
    ("F15", "Attacker on the network", "HiveMQ broker", "connect / subscribe / publish / retained-message attempts "
     "with no, guessed or stolen logins; rogue broker (attacks A1-A6)", "blocked by TLS + private CA, broker "
     "authentication and RBAC", "TB1"),
    ("F16", "Attacker on the network", "Ingest verify (Node-RED B)", "forged, malformed, tampered, replayed, "
     "re-topiced, delayed or seq-jumped envelopes via the broker (attacks A7-A13)", "rejected by the 10 ingest "
     "checks (HMAC signature, topic/asset, schema, freshness, replay and seq-jump guard)", "TB1 + TB2"),
]


def proc(ax, cx, cy, r, text, ec=BLUE):
    ax.add_patch(Circle((cx, cy), r, fc="white", ec=ec, lw=1.3, zorder=3))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=7.2, zorder=4, linespacing=1.1)


def ext(ax, x, y, w, h, text, ec=INK):
    from matplotlib.patches import Rectangle
    ax.add_patch(Rectangle((x, y), w, h, fc="white", ec=ec, lw=1.4, zorder=3))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=7.2, zorder=4, linespacing=1.1)


def store(ax, x, y, w, h, text):
    ax.add_patch(plt.Rectangle((x, y), w, h, fc=LIGHT["grey"], ec="none", zorder=2))
    ax.plot([x, x + w], [y, y], color=INK, lw=1.2, zorder=3)
    ax.plot([x, x + w], [y + h, y + h], color=INK, lw=1.2, zorder=3)
    ax.plot([x + 0.22, x + 0.22], [y, y + h], color=INK, lw=0.8, zorder=3)
    ax.text(x + 0.11, y + h / 2, "D", ha="center", va="center", fontsize=7, fontweight="bold", zorder=4)
    ax.text(x + 0.22 + (w - 0.22) / 2, y + h / 2, text, ha="center", va="center", fontsize=7.0, zorder=4,
            linespacing=1.05)


def tag(ax, x, y, fid, color=INK):
    ax.text(x, y, fid, ha="center", va="center", fontsize=6.8, fontweight="bold", color=color, zorder=7,
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec=color, lw=0.7))


def tb(ax, xs, ys, label, lx, ly, ha="left"):
    ax.plot(xs, ys, color=ORANGE, lw=1.3, ls=(0, (5, 3)), zorder=1)
    ax.text(lx, ly, label, ha=ha, va="center", fontsize=7, color=ORANGE, fontweight="bold", zorder=6)


def main() -> None:
    W, H = 6.5, 6.3
    fig = plt.figure(figsize=(W, H))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")

    ext(ax, 0.12, 5.45, 1.15, 0.55, "Attacker on\nthe network", ec=BAD)
    ext(ax, 0.12, 4.15, 1.15, 0.55, "Edge device /\ngateway (A)")
    proc(ax, 2.3, 4.42, 0.42, "HiveMQ\nbroker", ec=MUTED)
    proc(ax, 4.0, 4.42, 0.5, "Ingest\nverify\n(Node-RED B)")
    store(ax, 5.1, 4.17, 1.3, 0.5, "Flow context\non disk")
    proc(ax, 4.0, 2.5, 0.5, "Decision\nservice\n(FastAPI)")
    store(ax, 5.2, 2.25, 1.2, 0.5, "Model\nbundle")
    store(ax, 1.75, 2.25, 1.55, 0.5, "TimescaleDB")
    proc(ax, 2.3, 0.85, 0.42, "Grafana")
    ext(ax, 3.6, 0.45, 1.4, 0.55, "Technician\n(e-mail, browser)", ec=NAVY)

    # flows
    arrow(ax, (1.27, 4.42), (1.88, 4.42)); tag(ax, 1.73, 4.42, "F1")
    arrow(ax, (2.72, 4.42), (3.5, 4.42)); tag(ax, 3.38, 4.42, "F2")
    arrow(ax, (4.5, 4.48), (5.1, 4.48), both=True); tag(ax, 4.8, 4.62, "F3")
    ax.plot([0.7, 0.7, 5.75], [4.15, 3.75, 3.75], color=INK, lw=1.0, zorder=2)
    arrow(ax, (5.75, 3.75), (5.75, 4.17)); tag(ax, 5.2, 3.75, "F4")
    arrow(ax, (3.85, 3.94), (3.85, 3.0)); tag(ax, 3.68, 3.4, "F5")
    arrow(ax, (4.15, 3.0), (4.15, 3.94)); tag(ax, 4.32, 3.4, "F6")
    arrow(ax, (3.6, 4.12), (2.75, 2.75)); tag(ax, 3.0, 3.2, "F7")
    arrow(ax, (3.5, 2.5), (3.3, 2.5), both=True); tag(ax, 3.4, 2.73, "F8")
    arrow(ax, (5.2, 2.5), (4.5, 2.5)); tag(ax, 4.85, 2.5, "F9")
    ax.plot([4.42, 4.75, 4.75], [4.15, 3.85, 1.3], color=INK, lw=1.0, zorder=2)
    arrow(ax, (4.75, 1.3), (4.75, 1.0)); tag(ax, 4.75, 1.75, "F10")
    arrow(ax, (3.95, 1.0), (3.95, 2.0)); tag(ax, 3.78, 1.5, "F11")
    arrow(ax, (4.25, 1.0), (4.25, 2.0)); tag(ax, 4.42, 1.45, "F12")
    arrow(ax, (2.3, 2.25), (2.3, 1.27)); tag(ax, 2.3, 1.75, "F13")
    arrow(ax, (3.6, 0.75), (2.72, 0.8)); tag(ax, 3.15, 0.6, "F14")
    arrow(ax, (1.27, 5.65), (2.08, 4.8), color=BAD, ls="--"); tag(ax, 1.75, 5.3, "F15", BAD)
    ax.plot([1.27, 3.75], [5.85, 5.85], color=BAD, lw=1.0, ls="--", zorder=2)
    arrow(ax, (3.75, 5.85), (3.85, 4.9), color=BAD, ls="--"); tag(ax, 2.9, 5.85, "F16", BAD)
    ax.text(3.08, 5.85, "via the broker", ha="left", va="center", fontsize=6.5, color=BAD,
            bbox=dict(fc="white", ec="none", pad=0.5), zorder=6)

    # trust boundaries
    tb(ax, [1.55, 1.55], [3.95, 6.2], "TB1  OT -> broker", 1.6, 6.18)
    tb(ax, [3.22, 3.22], [3.95, 5.6], "TB2  broker -> IT", 3.17, 5.45, ha="right")
    from matplotlib.patches import FancyBboxPatch
    for (x, y, w, h), lab, lx, ly, ha in (((3.4, 0.2, 1.95, 1.05), "TB3  IT <-> people", 5.4, 0.3, "left"),
                                          ((1.6, 2.05, 1.85, 0.9), "TB4  app <-> DB", 1.6, 1.95, "left"),
                                          ((5.08, 2.08, 1.38, 0.85), "TB5  model files -> API", 6.45, 1.95, "right")):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.06", fc="none", ec=ORANGE,
                                    lw=1.3, ls=(0, (5, 3)), zorder=1))
        ax.text(lx, ly, lab, ha=ha, va="center", fontsize=7, color=ORANGE, fontweight="bold")
    # legend
    lx, ly = 0.12, 0.1
    ax.text(lx, ly + 1.95, "Legend", fontsize=7.5, fontweight="bold", va="bottom")
    ext(ax, lx, ly + 1.62, 0.32, 0.22, "")
    ax.text(lx + 0.4, ly + 1.73, "external entity", fontsize=6.8, va="center")
    ax.add_patch(Circle((lx + 0.16, ly + 1.35), 0.12, fc="white", ec=BLUE, lw=1.2))
    ax.text(lx + 0.4, ly + 1.35, "process", fontsize=6.8, va="center")
    store(ax, lx, ly + 0.87, 0.5, 0.22, "")
    ax.text(lx + 0.58, ly + 0.98, "data store", fontsize=6.8, va="center")
    ax.plot([lx, lx + 0.32], [ly + 0.62, ly + 0.62], color=ORANGE, lw=1.3, ls=(0, (5, 3)))
    ax.text(lx + 0.4, ly + 0.62, "trust boundary", fontsize=6.8, va="center")
    ax.plot([lx, lx + 0.32], [ly + 0.32, ly + 0.32], color=BAD, lw=1.0, ls="--")
    ax.text(lx + 0.4, ly + 0.32, "attack flow", fontsize=6.8, va="center")
    ax.text(lx, ly + 0.02, "Flows F1-F16: see dfd_flows.json", fontsize=6.5, color=MUTED, va="bottom")
    _ = GREY
    save(fig, "fig_6_1_dfd.png")
    out = [{"id": f, "from": a, "to": b, "data": d, "protocol_auth": p, "trust_boundary_crossed": t}
           for f, a, b, d, p, t in FLOWS]
    (DATA / "dfd_flows.json").write_text(json.dumps({
        "source": "docs/report/figure_scripts/fig_6_1_dfd.py (same list draws fig_6_1_dfd.png)",
        "trust_boundaries": {"TB1": "OT (edge) -> broker", "TB2": "broker -> IT (ingest)",
                             "TB3": "IT <-> people (e-mail, browser)", "TB4": "application <-> database (roles)",
                             "TB5": "model files -> decision service"},
        "note": "In the prototype every component runs on one PC bound to 127.0.0.1; the boundaries are logical "
                "(separate MQTT identities, keys, DB roles, signed files).",
        "flows": out}, indent=2), encoding="utf-8")
    print(f"wrote {DATA / 'dfd_flows.json'} ({len(out)} flows)")


if __name__ == "__main__":
    main()
