"""Draw the PlantPulse v2 architecture diagram and the end-to-end sequence diagram for chapter 4.

Thesis figures: fig_4_1_architecture.png (components in trust zones Plant/OT (simulated), Broker, IT and
People, with labelled flows; vertical layout) and fig_4_2_sequence.png (one reading end to end).
Report material (thesis), not part of the running system.

Based on: docs/architecture.mmd (components, zones, flow labels), nodered/functions/03_edge_build_sign.js,
04_ingest_verify.js (10 checks in order), 05_prepare_score.js, 06_assemble_record.js (one INSERT CTE,
22 params, headers deleted), 07_build_notification.js, plantpulse/service.py score() (DQ gate ->
history + features -> 4 calibrated models -> severity -> explanations -> alert lifecycle, alert row
persisted by the API), api/app.py (/feedback GET page then POST). Drawn with matplotlib patches because no
Mermaid renderer was available.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_4_architecture.py
"""

from __future__ import annotations

from _diagram import LIGHT, arrow, box, canvas, cyl, zone
from _style import BLUE, GREY, INK, MUTED, NAVY, ORANGE, save

FS = 7.0


def architecture() -> None:
    W, H = 6.5, 8.5
    fig, ax = canvas(W, H)
    zone(ax, 0.05, 7.42, 6.4, 1.03, "PLANT / OT (simulated)", ORANGE, fc=LIGHT["orange"])
    zone(ax, 0.05, 6.2, 6.4, 0.78, "BROKER zone", MUTED, fc=LIGHT["grey"])
    zone(ax, 0.05, 1.25, 6.4, 4.8, "IT zone (trusted, 127.0.0.1 only)", BLUE, fc=LIGHT["blue"], loc="tr")
    zone(ax, 0.05, 0.08, 6.4, 1.02, "PEOPLE", NAVY, fc=LIGHT["navy"], loc="tr")

    csv = cyl(ax, 0.35, 7.55, 1.9, 0.68, "telemetry_replay.csv\nAzure PdM test period,\n5 machines", fc="white", fs=FS)
    edge = box(ax, 3.2, 7.52, 3.0, 0.75, "Node-RED flow A: edge gateway\nread CSV, rate 5 msg/s; body + seq + sent_at;\n"
               "HMAC-SHA256 sign with the device key", fc="white", ec=ORANGE, fs=FS, bold_first=True)
    brk = box(ax, 3.2, 6.28, 3.0, 0.58, "HiveMQ CE (pp2-hivemq)\nTLS-only listener 8883, private CA (EC P-256),\n"
              "File RBAC extension", fc="white", ec=MUTED, fs=FS, bold_first=True)
    ing = box(ax, 0.35, 4.85, 2.4, 0.9, "Node-RED flow B: ingest\nverify signature, topic, schema,\nfreshness, "
              "replay + seq-jump guard;\nstore; e-mail", fc="white", ec=BLUE, fs=FS, bold_first=True)
    api = box(ax, 3.65, 4.85, 2.55, 0.9, "FastAPI decision service\ndata-quality gate, shared features,\n4 calibrated "
              "LightGBM, vibration rule,\nseverity, alert lifecycle", fc="white", ec=BLUE, fs=FS, bold_first=True)
    fb = box(ax, 0.35, 3.55, 1.55, 0.6, "Fallback\nrules only", fc="white", ec=BLUE, fs=FS, bold_first=True, ls="--")
    models = cyl(ax, 4.6, 3.45, 1.3, 0.68, "models/ bundle\nSHA-256 manifest\n+ HMAC, registry", fc="white", fs=FS)
    db = cyl(ax, 1.9, 2.35, 2.7, 0.85, "TimescaleDB (PG16)\ntelemetry, predictions, alerts, rejected_messages,\n"
             "audit_log, drift_metrics", fc="white", fs=FS)
    dash = box(ax, 0.35, 1.4, 1.7, 0.65, "Node-RED Dashboard 2.0\nv1 widgets, read-only feeds", fc="white", ec=BLUE,
               fs=FS, bold_first=True)
    graf = box(ax, 2.4, 1.4, 1.5, 0.65, "Grafana 11.3\nprovisioned dashboard", fc="white", ec=BLUE, fs=FS,
               bold_first=True)
    prom = box(ax, 4.3, 1.4, 1.65, 0.65, "Prometheus 2.54\nscrapes /metrics", fc="white", ec=BLUE, fs=FS,
               bold_first=True)
    tech = box(ax, 2.2, 0.25, 2.1, 0.6, "Technician\ne-mail + browser", fc="white", ec=NAVY, fs=FS, bold_first=True)

    # OT -> broker -> IT
    arrow(ax, (csv[0] + csv[2], 7.89), (edge[0], 7.89))
    arrow(ax, (4.7, edge[1]), (4.7, brk[1] + brk[3]))
    ax.text(4.63, 7.2, "MQTTS PUBLISH, user edge-gw (publish only)\nplantpulse/site1/assembly/line1/Mxxx/telemetry",
            ha="right", va="center", fontsize=FS, linespacing=1.1)
    ax.plot([brk[0], 1.55], [6.5, 6.5], color=INK, lw=1.0)
    arrow(ax, (1.55, 6.5), (1.55, ing[1] + ing[3]))
    ax.text(1.65, 6.54, "MQTTS SUBSCRIBE\nuser ingest (subscribe only)", ha="left", va="bottom", fontsize=FS,
            linespacing=1.1)
    # ingest <-> API
    arrow(ax, (ing[0] + ing[2], 5.5), (api[0], 5.5))
    ax.text(3.2, 5.53, "POST /score\n(X-API-Key)", ha="center", va="bottom", fontsize=6.6, linespacing=1.05)
    arrow(ax, (api[0], 5.1), (ing[0] + ing[2], 5.1))
    ax.text(3.2, 5.07, "JSON: risk,\nseverity, drivers,\nalert", ha="center", va="top", fontsize=6.6, linespacing=1.05)
    # ingest -> DB, ingest -> fallback -> DB
    arrow(ax, (2.6, ing[1]), (2.6, db[1] + db[3]))
    ax.text(2.67, 4.4, "INSERT (pp_ingest):\ntelemetry + prediction,\nrejected_messages", ha="left", va="center",
            fontsize=FS, linespacing=1.1)
    arrow(ax, (1.1, ing[1]), (1.1, fb[1] + fb[3]), ls="--")
    ax.text(1.17, 4.5, "API down", ha="left", va="center", fontsize=FS)
    ax.plot([1.1, 1.1], [fb[1], 2.75], color=INK, lw=1.0, ls="--")
    arrow(ax, (1.1, 2.75), (db[0], 2.75), ls="--")
    ax.text(1.16, 3.15, "store raw\nUNSCORED", ha="left", va="center", fontsize=6.6, linespacing=1.05)
    # API <-> DB, models -> API
    arrow(ax, (4.3, api[1]), (4.3, db[1] + db[3]), both=True)
    ax.text(4.23, 3.6, "pp_api: reference data,\nwarm start, alerts, audit", ha="right", va="center", fontsize=FS,
            linespacing=1.1)
    arrow(ax, (5.0, models[1] + models[3]), (5.0, api[1]))
    ax.text(5.07, 4.48, "verified at startup;\nabort if tampered", ha="left", va="center", fontsize=6.6,
            linespacing=1.05)
    # DB -> dashboards; Prometheus
    arrow(ax, (2.0, db[1]), (2.0, dash[1] + dash[3]))
    arrow(ax, (3.15, db[1]), (3.15, graf[1] + graf[3]))
    ax.text(2.57, 2.2, "pp_readonly", ha="center", va="center", fontsize=6.6)
    arrow(ax, (prom[0], 1.72), (graf[0] + graf[2], 1.72))
    arrow(ax, (6.07, prom[1] + prom[3]), (6.07, api[1]))
    ax.text(6.14, 3.0, "scrape /metrics (Bearer token)", rotation=90, ha="left", va="center", fontsize=6.6)
    # people
    ax.plot([ing[0], 0.2, 0.2], [5.3, 5.3, 0.55], color=INK, lw=1.0)
    arrow(ax, (0.2, 0.55), (tech[0], 0.55))
    ax.text(1.2, 0.6, "SMTP e-mail\n(alert open / escalate)", ha="center", va="bottom", fontsize=FS, linespacing=1.1)
    ax.plot([tech[0] + tech[2], 6.36, 6.36], [0.55, 0.55, 5.3], color=INK, lw=1.0)
    arrow(ax, (6.36, 5.3), (api[0] + api[2], 5.3))
    ax.text(5.33, 0.6, "confirm / dismiss (HMAC token):\nGET page, then POST /feedback", ha="center", va="bottom",
            fontsize=FS, linespacing=1.1)
    _ = GREY
    save(fig, "fig_4_1_architecture.png")


def sequence() -> None:
    W, H = 6.5, 7.55
    fig, ax = canvas(W, H)
    lanes = [("Edge\n(Node-RED A)", ORANGE), ("HiveMQ\nbroker", MUTED), ("Ingest\n(Node-RED B)", BLUE),
             ("Decision\nservice", BLUE), ("TimescaleDB", BLUE), ("Technician", NAVY)]
    xs = [0.55 + i * 1.08 for i in range(len(lanes))]
    top = H - 0.1
    for (name, col), x in zip(lanes, xs):
        box(ax, x - 0.48, top - 0.45, 0.96, 0.45, name, fc="white", ec=col, fs=7.5)
        ax.plot([x, x], [top - 0.45, 0.1], color=GREY, lw=0.9, ls=(0, (3, 3)), zorder=1)
    E, B, I, A, D, T = xs
    acts = []

    def act(x, y1, y2, col=BLUE):
        acts.append((x, y1, y2, col))

    def msg(x1, x2, y, text, ls="-", fs=6.6):
        arrow(ax, (x1, y), (x2, y), ls=ls, lw=1.0, head=7)
        ax.text((x1 + x2) / 2, y + 0.04, text, ha="center", va="bottom", fontsize=fs, linespacing=1.05, zorder=6,
                bbox=dict(fc="white", ec="none", pad=0.4))
        return y

    def note(x, y, w, text):
        h = (text.count("\n") + 1) * 0.118 + 0.1
        box(ax, x, y - h, w, h, text, fc="#FFFDF5", ec=GREY, fs=6.5, ha="left", round_=0.03, z=5)
        return y - h

    y = top - 0.58
    y_e0 = y
    y = note(E - 0.5, y, 1.65, "CSV line -> body (seq + 1,\nmsg_id, sent_at); sig =\nHMAC-SHA256(device key, body)")
    y -= 0.38
    msg(E + 0.06, B - 0.06, y, "PUBLISH envelope over\nTLS (user edge-gw)")
    act(E, y_e0, y - 0.05, ORANGE)
    y -= 0.42
    msg(B + 0.06, I - 0.06, y, "deliver (subscriber\nuser ingest, TLS)")
    y_i0 = y
    y = note(I + 0.1, y - 0.06, 2.8, "verify in this order, first failure rejects:\n"
             "1 MALFORMED_ENVELOPE  2 BAD_TOPIC  3 BAD_ASSET_ID\n4 BAD_SIGNATURE  5 MALFORMED_BODY\n"
             "6 TOPIC_ASSET_MISMATCH  7 BAD_SCHEMA\n8 STALE_OR_FUTURE  9 REPLAY_OR_OUT_OF_ORDER\n10 SEQ_JUMP")
    y -= 0.25
    msg(I + 0.06, D - 0.06, y, "rejected: INSERT rejected_messages (pp_ingest)", ls="--")
    y -= 0.38
    msg(I + 0.06, A - 0.06, y, "accepted: POST /score\n(X-API-Key)")
    y_a0 = y
    y = note(A + 0.1, y - 0.06, 2.05, "1 data-quality gate (BAD -> not scored)\n2 history + shared features\n"
             "3 4 calibrated LightGBM, failure_risk\n4 severity (+ vibration rule layer)\n"
             "5 explain: top 3 pred_contrib\n6 alert lifecycle: open / escalate /\n   update / close")
    y -= 0.32
    msg(A + 0.06, D - 0.06, y, "if the alert changed: INSERT / UPDATE alerts (pp_api)")
    y -= 0.38
    msg(A - 0.06, I + 0.06, y, "200 JSON: risk, severity,\ndrivers, alert")
    act(A, y_a0, y - 0.05)
    y -= 0.42
    msg(I + 0.06, D - 0.06, y, "delete msg.headers; ONE INSERT: CTE telemetry\n+ prediction (22 typed params, pp_ingest)")
    y -= 0.42
    msg(I + 0.06, T - 0.06, y, "e-mail only when the alert opens or escalates")
    act(I, y_i0, y - 0.05)
    y -= 0.42
    msg(T - 0.06, A + 0.06, y, "click link: GET /feedback/{id}?action&token\n-> shows a page only (link-scanner safe)")
    y_t0 = y
    y -= 0.42
    msg(T - 0.06, A + 0.06, y, "press button: POST /feedback (HMAC token)")
    y_a1 = y
    y -= 0.32
    msg(A + 0.06, D - 0.06, y, "UPDATE alerts, INSERT alert_feedback")
    act(A, y_a1, y - 0.05)
    act(T, y_t0 + 0.05, y_a1 - 0.05, NAVY)
    for x, y1, y2, col in acts:
        box(ax, x - 0.06, y2, 0.12, y1 - y2, "", fc=LIGHT["orange"] if col == ORANGE else LIGHT["blue"], ec=col,
            lw=0.8, round_=0.01, z=2)
    save(fig, "fig_4_2_sequence.png")


if __name__ == "__main__":
    architecture()
    sequence()
