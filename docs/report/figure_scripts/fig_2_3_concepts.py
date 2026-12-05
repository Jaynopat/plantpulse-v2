"""Draw the three conceptual diagrams for chapters 2 and 3.

Thesis figures: fig_2_1_maintenance_strategies.png (reactive -> preventive -> condition-based ->
predictive), fig_2_2_purdue_mapping.png (Purdue / ISA-95 levels 0-5 with the PlantPulse v2 components
placed on them) and fig_3_1_dsr_process.png (Peffers et al. DSR process with the PlantPulse phases 1-8
from CLAUDE.md section 11 mapped to each step).
Report material (thesis), not part of the running system.

Based on: CLAUDE.md sections 1, 2, 7 and 11; docs/architecture.mmd; docker-compose.yml /
docker-compose.secure.yml (all services bound to 127.0.0.1 on one PC). Drawn with matplotlib patches
because no Mermaid renderer was available.
Run from the repo root:  .venv\\Scripts\\python.exe docs\\report\\figure_scripts\\fig_2_3_concepts.py
"""

from __future__ import annotations

import textwrap

from matplotlib.patches import Rectangle

from _diagram import LIGHT, arrow, box, canvas
from _style import BLUE, GREY, INK, MUTED, NAVY, ORANGE, save


def maintenance_strategies(predictive_label: str = "PlantPulse v2",
                           name: str = "fig_2_1_maintenance_strategies.png") -> None:
    """predictive_label / name let the defence deck draw a copy without the version label (an absolute
    name saves outside the figures folder); the defaults reproduce the thesis figure unchanged."""
    fig, ax = canvas(6.5, 2.35)
    steps = [("Reactive", "run to failure", "Repair after the\nmachine breaks.", GREY, LIGHT["grey"]),
             ("Preventive", "time-based", "Replace parts on a fixed\ncalendar or usage\nschedule.", NAVY, LIGHT["navy"]),
             ("Condition-based", "monitoring", "Act when a measured\ncondition crosses\na limit.", ORANGE,
              LIGHT["orange"]),
             ("Predictive", predictive_label, "Forecast the failure\nfrom data and act\nbefore it happens.",
              BLUE, LIGHT["blue"])]
    w, g, x0, y0, h = 1.43, 0.22, 0.05, 0.62, 1.55
    for i, (t, sub, desc, ec, fc) in enumerate(steps):
        x = x0 + i * (w + g)
        box(ax, x, y0, w, h, "", fc=fc, ec=ec, lw=1.6 if i == 3 else 1.0)
        ax.text(x + w / 2, y0 + h - 0.2, t, ha="center", va="center", fontsize=9.5, fontweight="bold", color=INK)
        ax.text(x + w / 2, y0 + h - 0.44, f"({sub})", ha="center", va="center", fontsize=7.5, color=MUTED)
        ax.text(x + w / 2, y0 + 0.55, desc, ha="center", va="center", fontsize=8, color=INK, linespacing=1.2)
        if i < 3:
            arrow(ax, (x + w + 0.02, y0 + h / 2), (x + w + g - 0.02, y0 + h / 2), lw=1.3)
    arrow(ax, (x0 + 0.1, 0.3), (x0 + 4 * w + 3 * g - 0.1, 0.3), color=MUTED, lw=1.0)
    ax.text(3.25, 0.17, "more sensor data and analytics needed;  less unplanned downtime and fewer wasted parts",
            ha="center", va="top", fontsize=7.8, color=MUTED)
    save(fig, name)


def purdue() -> None:
    W, H = 6.5, 6.6
    fig, ax = canvas(W, H)
    levels = [("Level 5", "Enterprise network", 0.62),
              ("Level 4", "Site business planning\nand logistics", 0.95),
              ("Level 3.5", "Industrial DMZ", 0.82),
              ("Level 3", "Site operations\n(manufacturing ops)", 1.55),
              ("Level 2", "Area supervisory\ncontrol", 0.78),
              ("Level 1", "Basic control", 0.62),
              ("Level 0", "Physical process", 0.62)]
    y = H - 0.08
    band = {}
    for lv, name, h in levels:
        y -= h
        fc = LIGHT["orange"] if lv in ("Level 0", "Level 1", "Level 2") else (
            LIGHT["grey"] if lv == "Level 3.5" else LIGHT["blue"])
        ax.add_patch(Rectangle((0.05, y), W - 0.1, h - 0.04, fc=fc, ec="none", zorder=0))
        ax.text(0.15, y + h / 2 + 0.06, lv, ha="left", va="center", fontsize=8.5, fontweight="bold", color=INK)
        ax.text(0.15, y + h / 2 - 0.1, name, ha="left", va="top" if "\n" in name else "center", fontsize=7.5,
                color=INK, linespacing=1.1)
        band[lv] = (y, h - 0.04)
    X = 1.75  # component column starts here

    def at(lv, h, frac=0.5):
        yb, hb = band[lv]
        return yb + (hb - h) * frac

    ax.text(X, band["Level 5"][0] + band["Level 5"][1] / 2, "not part of the prototype (no ERP connection)",
            ha="left", va="center", fontsize=7.5, color=MUTED, style="italic")
    mail = box(ax, 3.0, at("Level 4", 0.62), 1.5, 0.62, "E-mail\nsent on alert\nopen / escalate", fc="white", ec=NAVY,
               fs=7.5, bold_first=True)
    tech = box(ax, 4.65, at("Level 4", 0.62), 1.75, 0.62,
               "Technician browser\nconfirm / dismiss page\n(HMAC-signed link)", fc="white", ec=NAVY, fs=7.5,
               bold_first=True)
    brk = box(ax, X, at("Level 3.5", 0.5, 0.85), 1.45, 0.5, "HiveMQ CE broker\nTLS 8883, login + RBAC", fc="white",
              ec=MUTED, fs=7.5, bold_first=True)
    yb3, hb3 = band["Level 3"]
    ing = box(ax, 2.15, yb3 + 0.8, 1.4, 0.6, "Node-RED flow B\ningest: verify + store", fc="white", fs=7.5,
              bold_first=True)
    api = box(ax, 3.7, yb3 + 0.8, 1.3, 0.6, "Decision service\nFastAPI, POST /score\n4 LightGBM models", fc="white",
              fs=7.5, bold_first=True)
    db = box(ax, 5.15, yb3 + 0.8, 1.25, 0.6, "TimescaleDB\nroles pp_ingest,\npp_api, pp_readonly", fc="white",
             fs=7.5, bold_first=True)
    graf = box(ax, 5.5, yb3 + 0.08, 0.9, 0.5, "Grafana\n+ Prometheus", fc="white", fs=7.5, bold_first=True)
    edge = box(ax, X, at("Level 2", 0.6), 2.6, 0.6, "Node-RED flow A: edge gateway\nbuild body, seq, HMAC-SHA256 sign",
               fc="white", fs=7.5, bold_first=True)
    box(ax, X, at("Level 1", 0.48), 2.6, 0.48, "Controllers / PLCs\nsimulated: CSV replay at 5 msg/s", fc="white",
        ec=MUTED, fs=7.5, bold_first=True)
    box(ax, X, at("Level 0", 0.48), 2.6, 0.48, "Sensors on 100 machines\nvolt, rotate, pressure, vibration (Azure PdM)",
        fc="white", ec=MUTED, fs=7.5, bold_first=True)
    ex, ey, ew, eh = edge
    bx, by, bw, bh = brk
    ix, iy, iw, ih = ing
    ax_, ay, aw, ah = api
    dx, dy_, dw, dh = db
    gx, gy, gw, gh = graf
    mx, my, mw, mh = mail
    tx, ty, tw, th = tech
    # edge -> broker: straight up the left corridor (passes Level 3 without touching its components)
    arrow(ax, (1.93, ey + eh), (1.93, by))
    ax.text(1.86, yb3 + hb3 / 2, "MQTTS publish (user edge-gw)", rotation=90, ha="right", va="center", fontsize=7)
    # broker -> ingest
    arrow(ax, (2.85, by), (2.85, iy + ih))
    ax.text(2.79, (by + iy + ih) / 2, "subscribe\n(user ingest)", ha="right", va="center", fontsize=7)
    # ingest -> API <-> DB
    arrow(ax, (ix + iw, iy + ih / 2), (ax_, ay + ah / 2))
    arrow(ax, (ax_ + aw, ay + ah / 2), (dx, dy_ + dh / 2), both=True)
    # ingest -> DB store, routed under the API box
    ax.plot([2.6, 2.6, 5.3], [iy, yb3 + 0.36, yb3 + 0.36], color=INK, lw=1.0)
    arrow(ax, (5.3, yb3 + 0.36), (5.3, dy_))
    ax.text(2.68, yb3 + 0.3, "INSERT telemetry + prediction (pp_ingest)", ha="left", va="top", fontsize=7)
    arrow(ax, (6.0, dy_), (6.0, gy + gh))
    # ingest -> e-mail; technician -> API
    arrow(ax, (3.4, iy + ih), (3.4, my))
    ax.text(3.46, by + bh / 2, "SMTP", ha="left", va="center", fontsize=7)
    arrow(ax, (4.85, ty), (4.85, ay + ah))
    ax.text(4.91, by + bh / 2, "GET page, then\nPOST /feedback", ha="left", va="center", fontsize=7)
    ax.text(W - 0.12, 0.1, "Prototype: every level runs on ONE Windows PC; all ports bound to 127.0.0.1.\n"
            "The OT / DMZ / IT boundaries are logical (separate MQTT identities, keys and DB roles).",
            ha="right", va="bottom", fontsize=7.3, color=MUTED, style="italic")
    save(fig, "fig_2_2_purdue_mapping.png")


def dsr() -> None:
    rows = [
        ("1  Problem\n    identification\n    and motivation",
         "PlantPulse v1 weaknesses: no TLS or authentication on MQTT; plaintext DB password in the flows; "
         "open Node-RED editor and model API; features computed twice (JavaScript vs Python, different std); "
         "random split leaks the future; duplicate alert e-mails; pickle model loading."),
        ("2  Define the\n    objectives of\n    a solution",
         "v2 target (CLAUDE.md sections 2-8): authenticated, signed and replay-protected ingest; ONE feature "
         "definition for training and serving; time-based evaluation with an embargo; calibrated, explainable, "
         "de-duplicated alerts; least-privilege database roles; signed model bundles."),
        ("3  Design and\n    development",
         "Phase 1 repo, Docker, schema + roles.  Phase 2 features, training, signed bundles.  Phase 3 decision "
         "service (FastAPI).  Phase 4 Node-RED edge + ingest flows.  Phase 5 TLS broker + RBAC.  Phase 6 "
         "Grafana, Prometheus, drift, CI.  Phase 8 containerised API."),
        ("4  Demonstration",
         "Phase 4: replay of the held-out test period (5 machines) through the whole pipeline; alert e-mail "
         "with working confirm / dismiss links.  Phase 5: the same replay over TLS."),
        ("5  Evaluation",
         "Phase 2: test metrics and ablations (v1 features, no monotone constraints).  Phase 7: spoofing, "
         "poisoning and evasion experiments, resilience tests R1-R6.  Acceptance: check_phase 1-8 and pytest."),
        ("6  Communication",
         "Thesis and defence; docs/ (CHANGELOG, results_*.md, FINAL_CHECKS.md); these figures."),
    ]
    # non-breaking space keeps "Phase 5" on one line (textwrap only breaks on ASCII whitespace)
    wrapped = [textwrap.fill(a.replace("Phase ", "Phase\u00a0"), 82) for _, a in rows]
    lh = 7.3 / 72 * 1.18
    heights = [max(len(w.splitlines()), s.count("\n") + 1) * lh + 0.22 for (s, _), w in zip(rows, wrapped)]
    gap = 0.2
    W, H = 6.5, sum(heights) + gap * (len(rows) - 1) + 0.45
    fig, ax = canvas(W, H)
    y = H - 0.08
    slots = []
    for (step, _), art, h in zip(rows, wrapped, heights):
        y -= h
        box(ax, 0.3, y, 1.4, h, step, fc=LIGHT["blue"], ec=BLUE, fs=8, ha="left")
        box(ax, 1.9, y, 4.55, h, art, fc="white", ec=GREY, fs=7.3, ha="left")
        arrow(ax, (1.72, y + h / 2), (1.88, y + h / 2), color=MUTED, lw=0.8, head=6)
        slots.append((y, h))
        y -= gap
    for (y1, _), (y2, h2) in zip(slots[:-1], slots[1:]):
        arrow(ax, (0.75, y1), (0.75, y2 + h2), lw=1.1)
    (ye, he), (yd, hd) = slots[4], slots[2]
    ax.plot([0.3, 0.12, 0.12], [ye + he / 2, ye + he / 2, yd + hd / 2], color=ORANGE, lw=1.1)
    arrow(ax, (0.12, yd + hd / 2), (0.3, yd + hd / 2), color=ORANGE, lw=1.1, head=6)
    ax.text(0.12, (ye + he / 2 + yd + hd / 2) / 2, "iterate", rotation=90, fontsize=7.5, color=ORANGE,
            ha="center", va="center", bbox=dict(fc="white", ec="none", pad=0.8))
    ax.text(0.3, 0.06, "Process: Peffers et al. (2007) design science research methodology.  "
            "Phases: CLAUDE.md section 11.", fontsize=7.2, color=MUTED, va="bottom")
    save(fig, "fig_3_1_dsr_process.png")


if __name__ == "__main__":
    maintenance_strategies()
    purdue()
    dsr()
