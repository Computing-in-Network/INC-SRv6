#!/usr/bin/env python3
"""Generate clean, balanced vector mechanism and stage diagrams for the INC-SRv6 paper.

Preserves Fig. 1 (`fig1_uav_srv6_scenario.png` / `.pdf`) as the 3D UAV scenario figure
and generates crisp, visually rich yet uncluttered vector diagrams for:
- Fig. 2 (`fig2_srh_pointer_mechanism`): Forward SRH recording & Reverse SRH-ACK suffix learning
- Fig. 3 (`fig4_stage2_discovery`): Single-pass confidence gate (a) & bounded binary cloning tree (b)
- Fig. 4 (`fig5_stage4_failover`): Local egress outage reroute (a) & 3-step SRH snapshot restoration (b)
"""

from __future__ import annotations

from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, Rectangle
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FIG_DIR = ROOT / "paper" / "figures"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "svg.fonttype": "none",
    "figure.dpi": 300,
    "savefig.dpi": 300,
})


def add_box(
    ax,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str = "",
    fc: str = "#F8FAFC",
    ec: str = "#1E293B",
    lw: float = 1.4,
    fontsize: float = 9.5,
    fontweight: str = "normal",
    color: str = "#0F172A",
    rounding: float = 0.018,
    ha: str = "center",
):
    box = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle=f"round,pad=0.008,rounding_size={rounding}",
        facecolor=fc,
        edgecolor=ec,
        linewidth=lw,
        zorder=3,
    )
    ax.add_patch(box)
    if text:
        tx = x + w / 2.0 if ha == "center" else x + 0.015
        ax.text(
            tx,
            y + h / 2.0,
            text,
            ha=ha,
            va="center",
            fontsize=fontsize,
            fontweight=fontweight,
            color=color,
            zorder=4,
            linespacing=1.25,
        )
    return box


def add_arrow(
    ax,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str = "#334155",
    lw: float = 1.8,
    ls: str = "-",
    rad: float = 0.0,
    label: str = "",
    lx: float | None = None,
    ly: float | None = None,
    lcolor: str | None = None,
    fontsize: float = 8.5,
):
    conn = f"arc3,rad={rad}"
    ax.annotate(
        "",
        xy=(x2, y2),
        xytext=(x1, y1),
        arrowprops=dict(
            arrowstyle="-|>,head_length=0.55,head_width=0.32",
            color=color,
            lw=lw,
            linestyle=ls,
            connectionstyle=conn,
            shrinkA=0,
            shrinkB=0,
        ),
        zorder=4,
    )
    if label:
        mx = (x1 + x2) / 2.0 if lx is None else lx
        my = (y1 + y2) / 2.0 if ly is None else ly
        ax.text(
            mx,
            my,
            label,
            ha="center",
            va="center",
            fontsize=fontsize,
            fontweight="bold",
            color=lcolor or color,
            bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none", alpha=0.92),
            zorder=5,
        )


def save_all(fig, stem: str) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for ext in ("pdf", "svg", "png"):
        fig.savefig(FIG_DIR / f"{stem}.{ext}", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def draw_fig2_srh_mechanism() -> None:
    """Fig. 2: Clean 3-column SRH Pointer & Suffix Learning State Diagram."""
    fig, ax = plt.subplots(figsize=(12.4, 5.8))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Top: Reference 3-hop topology S <-> A <-> B <-> D
    nodes = [
        (0.14, 0.89, "S", "Source S", "#DBEAFE", "#1D4ED8"),
        (0.38, 0.89, "A", "Relay A", "#F1F5F9", "#334155"),
        (0.62, 0.89, "B", "Relay B", "#F1F5F9", "#334155"),
        (0.86, 0.89, "D", "Destination D", "#FCE7F3", "#BE185D"),
    ]
    for x, y, lbl, sub, fc, ec in nodes:
        c = Circle((x, y), 0.032, facecolor=fc, edgecolor=ec, linewidth=2.0, zorder=4)
        ax.add_patch(c)
        ax.text(x, y, lbl, ha="center", va="center", fontsize=11.5, fontweight="bold", color=ec, zorder=5)
        ax.text(x, y + 0.055, sub, ha="center", va="center", fontsize=9.5, fontweight="bold", color=ec)

    for (x1, _, _, _, _, _), (x2, _, _, _, _, _) in zip(nodes[:-1], nodes[1:]):
        add_arrow(
            ax, x1 + 0.036, 0.902, x2 - 0.036, 0.902,
            color="#0284C7", lw=2.0, label="Forward (SL−−)", ly=0.932, fontsize=8.2,
        )
        add_arrow(
            ax, x2 - 0.036, 0.876, x1 + 0.036, 0.876,
            color="#BE185D", lw=1.9, ls="--", label="Reverse ACK (SL−−)", ly=0.844, fontsize=8.2,
        )

    # =========================================================================
    # (a) Forward Path: 3 clean register states (Relay A -> Relay B -> Dest D)
    # =========================================================================
    add_box(ax, 0.02, 0.46, 0.96, 0.33, "", fc="#F8FAFC", ec="#94A3B8", lw=1.2, rounding=0.015)
    ax.text(
        0.035, 0.755,
        "(a) Forward EXPLORE / DATA: Dynamic SID Write & Upstream Suffix Learning",
        ha="left", va="center", fontsize=10.5, fontweight="bold", color="#0369A1",
    )

    fwd_states = [
        (
            0.04,
            "1. Transit at Relay A  (SL = 15, DA = A)",
            [("[0]", "D", "#DBEAFE"), ("[1..14]", "…", "#E2E8F0"), ("[15]*", "A", "#FDE68A"), ("[16]", "S", "#FECDD3")],
            "Learns upstream:  S (h = 1)",
        ),
        (
            0.365,
            "2. Transit at Relay B  (SL = 14, DA = B)",
            [("[0]", "D", "#DBEAFE"), ("[14]*", "B", "#FDE68A"), ("[15]", "A", "#FECDD3"), ("[16]", "S", "#FECDD3")],
            "Learns suffix:  A (h = 1),  S (h = 2)",
        ),
        (
            0.69,
            "3. Arrival at Dest D  (Compacted, SL = 0)",
            [("[0]*", "D", "#FDE68A"), ("[1]", "B", "#FECDD3"), ("[2]", "A", "#FECDD3"), ("[3]", "S", "#FECDD3")],
            "Learns full suffix:  B, A, S (h = 1..3)",
        ),
    ]

    for bx, title, cells, note in fwd_states:
        ax.text(bx + 0.135, 0.695, title, ha="center", va="center", fontsize=9.3, fontweight="bold", color="#0F172A")
        cw = 0.27 / len(cells)
        for idx, (slot_lbl, val, c_fc) in enumerate(cells):
            cx = bx + idx * cw
            rect = Rectangle((cx, 0.545), cw, 0.115, facecolor=c_fc, edgecolor="#334155", linewidth=1.2, zorder=4)
            ax.add_patch(rect)
            ax.text(cx + cw / 2.0, 0.625, slot_lbl, ha="center", va="center", fontsize=8.2, fontweight="bold", color="#334155", zorder=5)
            ax.text(cx + cw / 2.0, 0.578, val, ha="center", va="center", fontsize=10.0, fontweight="bold", color="#0F172A", zorder=5)
        ax.text(bx + 0.135, 0.500, note, ha="center", va="center", fontsize=8.8, fontweight="bold", color="#0369A1")

    for x_arr in (0.318, 0.643):
        add_arrow(ax, x_arr, 0.602, x_arr + 0.038, 0.602, color="#0284C7", lw=2.0)

    # =========================================================================
    # (b) Reverse Path: 3 clean register states (Dest D -> Relay B -> Relay A)
    # =========================================================================
    add_box(ax, 0.02, 0.09, 0.96, 0.33, "", fc="#FDF2F8", ec="#F472B6", lw=1.2, rounding=0.015)
    ax.text(
        0.035, 0.385,
        "(b) Reverse SRH-ACK: Reversed Array [S, A, B, D] & Downstream Suffix Learning",
        ha="left", va="center", fontsize=10.5, fontweight="bold", color="#9D174D",
    )

    ack_states = [
        (
            0.69,
            "1. Reversed at Dest D  (SL = 2, DA = B)",
            [("[0]", "S", "#DBEAFE"), ("[1]", "A", "#DBEAFE"), ("[2]*", "B", "#FDE68A"), ("[3]", "D", "#BBF7D0")],
            "Reverses [D, B, A, S] → [S, A, B, D]",
        ),
        (
            0.365,
            "2. ACK at Relay B  (SL = 2 → 1, DA = A)",
            [("[0]", "S", "#DBEAFE"), ("[1]*", "A", "#FDE68A"), ("[2]", "B", "#BBF7D0"), ("[3]", "D", "#BBF7D0")],
            "Learns downstream:  D (h = 1)",
        ),
        (
            0.04,
            "3. ACK at Relay A  (SL = 1 → 0, DA = S)",
            [("[0]*", "S", "#FDE68A"), ("[1]", "A", "#BBF7D0"), ("[2]", "B", "#BBF7D0"), ("[3]", "D", "#BBF7D0")],
            "Learns suffix:  B (h = 1),  D (h = 2)",
        ),
    ]

    for bx, title, cells, note in ack_states:
        ax.text(bx + 0.135, 0.325, title, ha="center", va="center", fontsize=9.3, fontweight="bold", color="#0F172A")
        cw = 0.27 / len(cells)
        for idx, (slot_lbl, val, c_fc) in enumerate(cells):
            cx = bx + idx * cw
            rect = Rectangle((cx, 0.175), cw, 0.115, facecolor=c_fc, edgecolor="#334155", linewidth=1.2, zorder=4)
            ax.add_patch(rect)
            ax.text(cx + cw / 2.0, 0.255, slot_lbl, ha="center", va="center", fontsize=8.2, fontweight="bold", color="#334155", zorder=5)
            ax.text(cx + cw / 2.0, 0.208, val, ha="center", va="center", fontsize=10.0, fontweight="bold", color="#0F172A", zorder=5)
        ax.text(bx + 0.135, 0.130, note, ha="center", va="center", fontsize=8.8, fontweight="bold", color="#9D174D")

    for x_arr in (0.682, 0.357):
        add_arrow(ax, x_arr, 0.232, x_arr - 0.038, 0.232, color="#BE185D", lw=2.0)

    # Single-line compact legend bar at the bottom
    legend_items = [
        (0.03, "#FDE68A", "[SL]* Active Hop (IPv6.DA)"),
        (0.28, "#DBEAFE", "[0..SL−1] Future Slots"),
        (0.51, "#FECDD3", "Forward Learned Suffix"),
        (0.76, "#BBF7D0", "Reverse Learned Suffix"),
    ]
    for lx, lcol, ltxt in legend_items:
        rect = Rectangle((lx, 0.025), 0.020, 0.032, facecolor=lcol, edgecolor="#334155", lw=1.0)
        ax.add_patch(rect)
        ax.text(lx + 0.026, 0.041, ltxt, ha="left", va="center", fontsize=8.8, fontweight="bold", color="#1E293B")

    fig.tight_layout(pad=0.2)
    save_all(fig, "fig2_srh_pointer_mechanism")


def draw_fig4_stage2_discovery() -> None:
    """Fig. 3: Clean Stage 2 Single-Pass Confidence Gate (a) & Bounded Binary Cloning Tree (b)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.0), gridspec_kw={"width_ratios": [1.0, 1.08]})

    # =========================================================================
    # Panel (a): 4-Neighbor Bar Chart without clutter box
    # =========================================================================
    neighbors = ["Neighbor C\n(ACK Next Hop)", "Neighbor X", "Neighbor Y", "Neighbor Z"]
    prior_w = [0.25, 0.25, 0.25, 0.25]
    post_w = [0.764, 0.079, 0.079, 0.079]

    x = np.arange(len(neighbors))
    width = 0.34
    b1 = ax1.bar(x - width / 2, prior_w, width, label="Uniform Prior (0.250)", color="#CBD5E1", edgecolor="#334155", lw=0.9)
    b2 = ax1.bar(x + width / 2, post_w, width, label="After 1st ACK (h = 2, α = 0.685)", color="#10B981", edgecolor="#065F46", lw=0.9)

    ax1.axhline(0.51, color="#DC2626", linestyle="--", linewidth=1.8, label="Confidence Gate θ = 0.51")

    for bar in list(b1) + list(b2):
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2.0, h + 0.022, f"{h:.3f}", ha="center", va="bottom", fontsize=8.5, fontweight="bold", color="#0F172A")

    ax1.set_ylim(0, 1.02)
    ax1.set_xticks(x)
    ax1.set_xticklabels(neighbors, fontsize=9.0, fontweight="bold")
    ax1.set_ylabel("Routing Weight w_u(D, v)", fontsize=9.8, fontweight="bold")
    ax1.set_title("(a) Single-Pass Confidence Gate (θ = 0.51)", fontsize=10.8, fontweight="bold", pad=10)
    ax1.legend(loc="upper right", fontsize=8.5, frameon=True)
    ax1.grid(True, axis="y", linestyle="--", alpha=0.35)
    ax1.spines[["top", "right"]].set_visible(False)

    # =========================================================================
    # Panel (b): Clean 3-Level Binary Tree without formula box
    # =========================================================================
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis("off")
    ax2.set_title("(b) Bounded Binary Cloning Tree (split_rem: 2 → 1 → 0)", fontsize=10.8, fontweight="bold", pad=10)

    tree_nodes = [
        (0.50, 0.82, "Source S\nsplit_rem = 2", "#DBEAFE", "#1D4ED8", 0.30, 0.16),
        (0.25, 0.48, "Relay A1\nsplit_rem = 1", "#DCFCE7", "#15803D", 0.25, 0.15),
        (0.75, 0.48, "Relay A2\nsplit_rem = 1", "#DCFCE7", "#15803D", 0.25, 0.15),
        (0.12, 0.14, "Leaf B1\nsplit_rem = 0", "#F1F5F9", "#475569", 0.19, 0.15),
        (0.37, 0.14, "Leaf B2\nsplit_rem = 0", "#F1F5F9", "#475569", 0.19, 0.15),
        (0.63, 0.14, "Leaf B3\nsplit_rem = 0", "#F1F5F9", "#475569", 0.19, 0.15),
        (0.88, 0.14, "Leaf B4\nsplit_rem = 0", "#F1F5F9", "#475569", 0.19, 0.15),
    ]
    for nx, ny, nlbl, nfc, nec, nw, nh in tree_nodes:
        add_box(ax2, nx - nw / 2.0, ny - nh / 2.0, nw, nh, nlbl, fc=nfc, ec=nec, lw=1.5, fontsize=8.8, fontweight="bold")

    edges = [
        (0, 1, "Branch 1"),
        (0, 2, "Branch 2"),
        (1, 3, ""),
        (1, 4, ""),
        (2, 5, ""),
        (2, 6, ""),
    ]
    for i, j, elbl in edges:
        x1, y1 = tree_nodes[i][0], tree_nodes[i][1] - tree_nodes[i][6] / 2.0
        x2, y2 = tree_nodes[j][0], tree_nodes[j][1] + tree_nodes[j][6] / 2.0
        add_arrow(ax2, x1, y1, x2, y2, color="#334155", lw=1.6, label=elbl, fontsize=8.0)

    fig.tight_layout()
    save_all(fig, "fig4_stage2_discovery")


def draw_fig5_stage4_failover() -> None:
    """Fig. 4: Clean Stage 4 Local Failover Topology (a) & 3-Step SRH Register Rollback (b)."""
    fig, ax = plt.subplots(figsize=(12.2, 4.1))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Left panel: Clean Local Failover Topology (no aging text box!)
    add_box(ax, 0.015, 0.06, 0.34, 0.86, "", fc="#F8FAFC", ec="#94A3B8", lw=1.2)
    ax.text(0.185, 0.86, "(a) Local Egress Failover", ha="center", va="center", fontsize=10.5, fontweight="bold", color="#0F172A")

    r_circle = Circle((0.09, 0.46), 0.055, facecolor="#DBEAFE", edgecolor="#1D4ED8", lw=2.0, zorder=4)
    vfail_circle = Circle((0.28, 0.68), 0.052, facecolor="#FEE2E2", edgecolor="#B91C1C", lw=2.0, zorder=4)
    valt_circle = Circle((0.28, 0.24), 0.052, facecolor="#DCFCE7", edgecolor="#15803D", lw=2.0, zorder=4)
    ax.add_patch(r_circle)
    ax.add_patch(vfail_circle)
    ax.add_patch(valt_circle)
    ax.text(0.09, 0.46, "Relay\nR", ha="center", va="center", fontsize=9.5, fontweight="bold", color="#1E3A8A", zorder=5)
    ax.text(0.28, 0.68, "v_fail", ha="center", va="center", fontsize=9.5, fontweight="bold", color="#991B1B", zorder=5)
    ax.text(0.28, 0.24, "v_alt", ha="center", va="center", fontsize=9.5, fontweight="bold", color="#166534", zorder=5)

    add_arrow(ax, 0.142, 0.50, 0.232, 0.645, color="#DC2626", lw=2.0, ls="--")
    ax.text(0.165, 0.66, "✗ Link Down\nw(v_fail) ← 0", ha="center", va="center", fontsize=8.6, fontweight="bold", color="#DC2626")
    add_arrow(ax, 0.142, 0.42, 0.232, 0.275, color="#15803D", lw=2.2)
    ax.text(0.175, 0.24, "✓ Reroute\nto v_alt", ha="center", va="center", fontsize=8.6, fontweight="bold", color="#15803D")

    # Right panel: Clean 3-Step SRH Register Rollback & Rewrite
    ax.text(0.68, 0.90, "(b) Pre-Hop SRH Snapshot Restoration & Header Rewrite", ha="center", va="center", fontsize=10.5, fontweight="bold", color="#0F172A")

    steps = [
        (
            0.62,
            "1. Pre-Hop Snapshot σ  (SL = 14, DA = R)",
            [("[0] = D", "#DBEAFE"), ("[1..13] = …", "#E2E8F0"), ("[14]* = R", "#FDE68A"), ("[15] = A", "#FECDD3"), ("[16] = S", "#FECDD3")],
            "#F8FAFC", "#64748B",
        ),
        (
            0.34,
            "2. Failed Egress Attempt  (SL = 13, DA = v_fail  →  Link Down)",
            [("[0] = D", "#DBEAFE"), ("[13]* = v_fail", "#FCA5A5"), ("[14] = R", "#FECDD3"), ("[15] = A", "#FECDD3"), ("[16] = S", "#FECDD3")],
            "#FEF2F2", "#DC2626",
        ),
        (
            0.06,
            "3. Restore σ (SL ← 14) & Rewrite Alternate  (SL = 13, DA = v_alt)",
            [("[0] = D", "#DBEAFE"), ("[13]* = v_alt", "#86EFAC"), ("[14] = R", "#FECDD3"), ("[15] = A", "#FECDD3"), ("[16] = S", "#FECDD3")],
            "#F0FDF4", "#16A34A",
        ),
    ]

    for sy, stitle, scells, sfc, sec in steps:
        add_box(ax, 0.38, sy, 0.60, 0.22, "", fc=sfc, ec=sec, lw=1.4, rounding=0.015)
        ax.text(0.40, sy + 0.175, stitle, ha="left", va="center", fontsize=9.2, fontweight="bold", color="#0F172A")
        cw = 0.56 / len(scells)
        for idx, (ctxt, ccol) in enumerate(scells):
            cx = 0.40 + idx * cw
            rect = Rectangle((cx, sy + 0.03), cw, 0.105, facecolor=ccol, edgecolor="#334155", lw=1.1, zorder=4)
            ax.add_patch(rect)
            ax.text(cx + cw / 2.0, sy + 0.082, ctxt, ha="center", va="center", fontsize=8.8, fontweight="bold", color="#0F172A", zorder=5)

    add_arrow(ax, 0.68, 0.62, 0.68, 0.565, color="#DC2626", lw=1.8)
    add_arrow(ax, 0.68, 0.34, 0.68, 0.285, color="#16A34A", lw=1.8)

    fig.tight_layout(pad=0.2)
    save_all(fig, "fig5_stage4_failover")


def main() -> None:
    draw_fig2_srh_mechanism()
    draw_fig4_stage2_discovery()
    draw_fig5_stage4_failover()
    print("Generated balanced vector schematics in", FIG_DIR)


if __name__ == "__main__":
    main()
