"""Small drawing helpers (boxes, arrows, dashed zones) for the thesis diagrams.

Thesis material: imported by the diagram scripts (fig_2_*, fig_3_1, fig_4_*, fig_6_1); no figure of its own.
Diagrams are drawn with matplotlib patches because no Mermaid renderer was available.
Report material (thesis), not part of the running system.

Coordinates are in INCHES on a canvas of the figure's size, so font sizes and gaps are predictable.
"""

from __future__ import annotations

from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

from _style import INK, MUTED, plt

LIGHT = {"blue": "#EAF2FB", "orange": "#FDF1EC", "grey": "#F3F3F1", "navy": "#E6E9EE", "green": "#E8F4E8",
         "red": "#FBEAEA", "warn": "#FBF3E4", "white": "#FFFFFF"}


def canvas(w: float, h: float):
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text, fc="#FFFFFF", ec=INK, fs=8, lw=1.0, bold_first=False, round_=0.06, ls="-",
        ha="center", color=INK, z=3, shape="round"):
    """Rounded box with (x, y) = lower-left corner. bold_first makes the first line a bold title."""
    style = f"round,pad=0,rounding_size={round_}" if shape == "round" else "square,pad=0"
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=style, fc=fc, ec=ec, lw=lw, ls=ls, zorder=z))
    tx = x + w / 2 if ha == "center" else x + 0.08
    if bold_first and "\n" in text:
        first, rest = text.split("\n", 1)
        n_rest = rest.count("\n") + 1
        lh = fs / 72 * 1.22
        top = y + h / 2 + (n_rest * lh) / 2
        ax.text(tx, top, first, ha=ha, va="center", fontsize=fs, fontweight="bold", color=color, zorder=z + 1)
        ax.text(tx, top - lh * 0.55, rest, ha=ha, va="top", fontsize=fs - 0.5, color=color, zorder=z + 1,
                linespacing=1.15)
    else:
        ax.text(tx, y + h / 2, text, ha=ha, va="center", fontsize=fs, color=color, zorder=z + 1,
                fontweight="bold" if bold_first else "normal", linespacing=1.15)
    return (x, y, w, h)


def cyl(ax, x, y, w, h, text, fc="#FFFFFF", ec=INK, fs=8, lw=1.0, z=3, bold_first=True):
    """Data store drawn as a box with a double top line (threat-model 'store' style)."""
    ax.add_patch(Rectangle((x, y), w, h, fc=fc, ec=ec, lw=lw, zorder=z))
    ax.plot([x, x + w], [y + h - 0.07, y + h - 0.07], color=ec, lw=lw, zorder=z + 1)
    return box(ax, x, y, w, h - 0.07, text, fc="none", ec="none", fs=fs, bold_first=bold_first, z=z + 1)


def zone(ax, x, y, w, h, label, ec, fc="none", fs=8.5, loc="tl", lw=1.4):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.08", fc=fc, ec=ec, lw=lw,
                                ls=(0, (5, 3)), zorder=1))
    if loc == "tl":
        ax.text(x + 0.1, y + h - 0.08, label, ha="left", va="top", fontsize=fs, fontweight="bold", color=ec, zorder=2)
    elif loc == "tr":
        ax.text(x + w - 0.1, y + h - 0.08, label, ha="right", va="top", fontsize=fs, fontweight="bold", color=ec,
                zorder=2)
    elif loc == "bl":
        ax.text(x + 0.1, y + 0.08, label, ha="left", va="bottom", fontsize=fs, fontweight="bold", color=ec, zorder=2)


def arrow(ax, p1, p2, label=None, color=INK, lw=1.0, ls="-", fs=7.2, lpos=0.5, loff=(0, 0), rad=0.0,
          both=False, ha="center", va="center", lbg="white", z=4, head=8):
    st = "<|-|>" if both else "-|>"
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle=st, mutation_scale=head, color=color, lw=lw, ls=ls,
                                 connectionstyle=f"arc3,rad={rad}", zorder=z, shrinkA=0, shrinkB=0))
    if label:
        mx = p1[0] + (p2[0] - p1[0]) * lpos + loff[0]
        my = p1[1] + (p2[1] - p1[1]) * lpos + loff[1]
        ax.text(mx, my, label, fontsize=fs, ha=ha, va=va, color=color if color != MUTED else INK, zorder=z + 1,
                linespacing=1.1, bbox=dict(fc=lbg, ec="none", pad=0.6) if lbg else None)


def poly_arrow(ax, pts, label=None, color=INK, lw=1.0, ls="-", fs=7.2, lseg=0, lpos=0.5, loff=(0, 0), ha="center",
               va="center", z=4):
    """Orthogonal multi-segment arrow through pts; head on the last segment."""
    for a, b in zip(pts[:-2], pts[1:-1]):
        ax.plot([a[0], b[0]], [a[1], b[1]], color=color, lw=lw, ls=ls, zorder=z, solid_capstyle="butt")
    arrow(ax, pts[-2], pts[-1], color=color, lw=lw, ls=ls, z=z)
    if label:
        a, b = pts[lseg], pts[lseg + 1]
        ax.text(a[0] + (b[0] - a[0]) * lpos + loff[0], a[1] + (b[1] - a[1]) * lpos + loff[1], label, fontsize=fs,
                ha=ha, va=va, color=INK, zorder=z + 1, linespacing=1.1, bbox=dict(fc="white", ec="none", pad=0.6))
