#!/usr/bin/env python3
"""Generate clean, vector-crisp mechanism, flowchart, and stage diagrams for the INC-SRv6 paper.

Figure Plan (replacing the crowded old 2-panel Fig. 1 and 4-panel Fig. 2):
- Fig. 1 (`fig1_uav_srv6_scenario.png` / `.pdf`): Section 3.1 — Clean 3D Dynamic UAV Network Scenario (single uncluttered panel).
- Fig. 2 (`fig2_srh_pointer_mechanism.png` / `.pdf`): Section 3.2 — Core In-Network SRv6 SRH & SL Pointer State Register Mechanism (forward dynamic SID write + upstream suffix learning vs. reverse SRH-ACK pointer traversal + downstream suffix learning).
- Fig. 3 (`fig3_algorithm_flowchart.png` / `.pdf`): Section 4.1 — INC-SRv6 Router Packet Processing Algorithm Flowchart (paired with Algorithm 1 pseudocode).
- Fig. 4 (`fig4_stage2_discovery.png` / `.pdf`): Section 4.3 — Stage 2 Single-Pass Confidence Gate (theta=0.51) & Bounded Least-Probed Binary Cloning (split_rem: 2 -> 1 -> 0).
- Fig. 5 (`fig5_stage4_failover.png` / `.pdf`): Section 4.5 — Stage 4 L3 Link-Down Pre-Hop SRH Snapshot Restoration, Local Fast Failover & Lazy Exponential Aging.
"""

from __future__ import annotations

from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon, Circle, Rectangle
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
FIG_DIR = ROOT / "paper" / "figures"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "figure.dpi": 300,
    "savefig.dpi": 300,
})


def add_box(
    ax,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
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


def add_diamond(
    ax,
    cx: float,
    cy: float,
    w: float,
    h: float,
    text: str,
    fc: str = "#FEF3C7",
    ec: str = "#B45309",
    lw: float = 1.5,
    fontsize: float = 9.0,
):
    pts = np.array([
        [cx, cy + h / 2.0],
        [cx + w / 2.0, cy],
        [cx, cy - h / 2.0],
        [cx - w / 2.0, cy],
    ])
    poly = Polygon(pts, closed=True, facecolor=fc, edgecolor=ec, linewidth=lw, zorder=3)
    ax.add_patch(poly)
    ax.text(
        cx,
        cy,
        text,
        ha="center",
        va="center",
        fontsize=fontsize,
        fontweight="bold",
        color="#78350F",
        zorder=4,
        linespacing=1.18,
    )
    return poly


def add_arrow(
    ax,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    color: str = "#334155",
    lw: float = 1.6,
    ls: str = "-",
    rad: float = 0.0,
    label: str = "",
    lx: float | None = None,
    ly: float | None = None,
    lcolor: str | None = None,
    fontsize: float = 8.4,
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


def draw_fig2_srh_mechanism() -> None:
    """Generate Fig. 2: Core In-Network SRv6 Packet & SL Pointer State Register Mechanism."""
    fig, ax = plt.subplots(figsize=(13.6, 7.3))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Title banner
    ax.text(
        0.5,
        0.968,
        "INC-SRv6 In-Network SRH & SL Pointer State Register Mechanism",
        ha="center",
        va="center",
        fontsize=13.5,
        fontweight="bold",
        color="#0F172A",
    )
    ax.text(
        0.5,
        0.930,
        "Core Invariant (RFC 8754):   IPv6.DA = SRH.segment_list[SL]   |   "
        "Pre-Allocated Slots [0 .. SL−1]   vs.   Traversed Suffix [SL .. LastEntry]",
        ha="center",
        va="center",
        fontsize=9.6,
        fontweight="bold",
        color="#1E40AF",
        bbox=dict(boxstyle="round,pad=0.30", facecolor="#EFF6FF", edgecolor="#93C5FD", lw=1.2),
    )

    # Top: 3-Hop Reference Topology S -> A -> B -> D
    nodes = [
        (0.14, 0.825, "S", "Source S", "#DBEAFE", "#1D4ED8"),
        (0.38, 0.825, "A", "Relay A", "#F1F5F9", "#334155"),
        (0.62, 0.825, "B", "Relay B", "#F1F5F9", "#334155"),
        (0.86, 0.825, "D", "Destination D", "#FCE7F3", "#BE185D"),
    ]
    for x, y, lbl, sub, fc, ec in nodes:
        c = Circle((x, y), 0.031, facecolor=fc, edgecolor=ec, linewidth=2.0, zorder=4)
        ax.add_patch(c)
        ax.text(x, y, lbl, ha="center", va="center", fontsize=11.5, fontweight="bold", color=ec, zorder=5)
        ax.text(x, y + 0.045, sub, ha="center", va="center", fontsize=9.2, fontweight="bold", color=ec)

    # Forward EXPLORE arrows (top) and Reverse SRH-ACK arrows (bottom)
    for (x1, _, _, _, _, _), (x2, _, _, _, _, _) in zip(nodes[:-1], nodes[1:]):
        add_arrow(
            ax, x1 + 0.035, 0.835, x2 - 0.035, 0.835,
            color="#0284C7", lw=2.0, label="Forward EXPLORE / DATA (SL−−)",
            ly=0.858, fontsize=8.0,
        )
        add_arrow(
            ax, x2 - 0.035, 0.813, x1 + 0.035, 0.813,
            color="#BE185D", lw=1.9, ls="--", label="Reverse SRH-ACK (SL−−)",
            ly=0.790, fontsize=8.0,
        )

    # =========================================================================
    # TRACK 1: Forward Dynamic SID Recording & Upstream Suffix Learning
    # =========================================================================
    add_box(
        ax, 0.02, 0.43, 0.96, 0.320, "",
        fc="#F8FAFC", ec="#94A3B8", lw=1.2, rounding=0.015,
    )
    ax.text(
        0.035, 0.722,
        "(a) Forward Path (EXPLORE / DATA): SL Pointer Decrement, Dynamic SID Recording & Stage 1 Upstream Suffix Learning",
        ha="left", va="center", fontsize=10.3, fontweight="bold", color="#0369A1",
    )

    fwd_states = [
        (
            0.035,
            "1. At Source S (Originate)",
            "SL = 16  |  IPv6.DA = A",
            [("[0]", "D", "#DBEAFE"), ("[1..15]", "empty", "#E2E8F0"), ("[16]*", "S", "#FDE68A")],
            "Allocates 17 slots (LastEntry=16);\nwrites target [0]=D and origin [16]=S.",
        ),
        (
            0.275,
            "2. Transit at Relay A",
            "SL ← 15  |  IPv6.DA ← B",
            [("[0]", "D", "#DBEAFE"), ("[1..14]", "empty", "#E2E8F0"), ("[15]*", "A", "#FDE68A"), ("[16]", "S", "#FECDD3")],
            "Stage 1 learns upstream S (h=1);\nStage 3 writes [15] ← A, selects B.",
        ),
        (
            0.515,
            "3. Transit at Relay B",
            "SL ← 14  |  IPv6.DA ← D",
            [("[0]", "D", "#DBEAFE"), ("[14]*", "B", "#FDE68A"), ("[15]", "A", "#FECDD3"), ("[16]", "S", "#FECDD3")],
            "Stage 1 scans suffix [15..16]:\nlearns A (h=1) & S (h=2) via A.",
        ),
        (
            0.755,
            "4. Arrival at Destination D",
            "Compact SRH → SL = 0",
            [("[0]*", "D", "#FDE68A"), ("[1]", "B", "#FECDD3"), ("[2]", "A", "#FECDD3"), ("[3]", "S", "#FECDD3")],
            "Direct neighbor compaction;\nD learns full upstream suffix [B, A, S].",
        ),
    ]

    for bx, title, sl_txt, cells, note in fwd_states:
        ax.text(bx + 0.105, 0.680, title, ha="center", va="center", fontsize=9.1, fontweight="bold", color="#0F172A")
        ax.text(bx + 0.105, 0.648, sl_txt, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#0369A1")
        cw = 0.21 / len(cells)
        for idx, (slot_lbl, val, c_fc) in enumerate(cells):
            cx = bx + idx * cw
            rect = Rectangle((cx, 0.552), cw, 0.074, facecolor=c_fc, edgecolor="#334155", linewidth=1.1, zorder=4)
            ax.add_patch(rect)
            ax.text(cx + cw / 2.0, 0.604, slot_lbl, ha="center", va="center", fontsize=7.5, fontweight="bold", color="#334155", zorder=5)
            ax.text(cx + cw / 2.0, 0.572, val, ha="center", va="center", fontsize=8.7, fontweight="bold", color="#0F172A", zorder=5)
        ax.text(bx + 0.105, 0.486, note, ha="center", va="center", fontsize=8.0, color="#334155", linespacing=1.25)

    for x_arr in (0.248, 0.488, 0.728):
        add_arrow(ax, x_arr, 0.589, x_arr + 0.024, 0.589, color="#0284C7", lw=1.8)

    # =========================================================================
    # TRACK 2: Destination SRH-ACK Reversal & Downstream Suffix Learning
    # =========================================================================
    add_box(
        ax, 0.02, 0.065, 0.96, 0.335, "",
        fc="#FDF2F8", ec="#F472B6", lw=1.2, rounding=0.015,
    )
    ax.text(
        0.035, 0.372,
        "(b) Reverse Path (Unicast SRH-ACK): Array Reversal at D, Deterministic SL−− Traversal & Downstream Suffix Learning",
        ha="left", va="center", fontsize=10.3, fontweight="bold", color="#9D174D",
    )

    ack_states = [
        (
            0.755,
            "1. At Destination D (Reverse)",
            "LastEntry=3, SL=2 | DA=B",
            [("[0]", "S", "#DBEAFE"), ("[1]", "A", "#DBEAFE"), ("[2]*", "B", "#FDE68A"), ("[3]", "D", "#BBF7D0")],
            "Reverses [D,B,A,S] → [S,A,B,D];\nsets SL=2 so IPv6.DA = B.",
        ),
        (
            0.515,
            "2. SRH-ACK at Relay B",
            "SL ← 1  |  IPv6.DA ← A",
            [("[0]", "S", "#DBEAFE"), ("[1]*", "A", "#FDE68A"), ("[2]", "B", "#BBF7D0"), ("[3]", "D", "#BBF7D0")],
            "Stage 1 learns D (h=1, w>0.51);\nStage 3 decrements SL ← 1 (DA=A).",
        ),
        (
            0.275,
            "3. SRH-ACK at Relay A",
            "SL ← 0  |  IPv6.DA ← S",
            [("[0]*", "S", "#FDE68A"), ("[1]", "A", "#BBF7D0"), ("[2]", "B", "#BBF7D0"), ("[3]", "D", "#BBF7D0")],
            "Stage 1 scans [2..3]: learns B (h=1)\n& D (h=2, w>0.51); sets SL ← 0.",
        ),
        (
            0.035,
            "4. Arrival at Source S",
            "SL == 0  |  Gate Open!",
            [("[0]*", "S", "#FDE68A"), ("[1]", "A", "#BBF7D0"), ("[2]", "B", "#BBF7D0"), ("[3]", "D", "#BBF7D0")],
            "S learns A (h=1), B (h=2), D (h=3)\nwith w_S(D,A) > 0.51 → releases DATA.",
        ),
    ]

    for bx, title, sl_txt, cells, note in ack_states:
        ax.text(bx + 0.105, 0.328, title, ha="center", va="center", fontsize=9.1, fontweight="bold", color="#0F172A")
        ax.text(bx + 0.105, 0.295, sl_txt, ha="center", va="center", fontsize=8.5, fontweight="bold", color="#9D174D")
        cw = 0.21 / len(cells)
        for idx, (slot_lbl, val, c_fc) in enumerate(cells):
            cx = bx + idx * cw
            rect = Rectangle((cx, 0.198), cw, 0.074, facecolor=c_fc, edgecolor="#334155", linewidth=1.1, zorder=4)
            ax.add_patch(rect)
            ax.text(cx + cw / 2.0, 0.250, slot_lbl, ha="center", va="center", fontsize=7.5, fontweight="bold", color="#334155", zorder=5)
            ax.text(cx + cw / 2.0, 0.218, val, ha="center", va="center", fontsize=8.7, fontweight="bold", color="#0F172A", zorder=5)
        ax.text(bx + 0.105, 0.130, note, ha="center", va="center", fontsize=8.0, color="#334155", linespacing=1.25)

    for x_arr in (0.752, 0.512, 0.272):
        add_arrow(ax, x_arr, 0.235, x_arr - 0.024, 0.235, color="#BE185D", lw=1.8)

    # Legend strip at bottom (2x2 clean grid so zero overlap)
    legend_items = [
        (0.06, 0.032, "#FDE68A", "[SL]* : Active Pointer Slot (IPv6.DA)"),
        (0.52, 0.032, "#DBEAFE", "[0..SL−1] : Pre-Allocated / Next-Hop Slots"),
        (0.06, 0.005, "#FECDD3", "[SL+1..LastEntry] : Upstream Suffix (Forward EXPLORE / DATA)"),
        (0.52, 0.005, "#BBF7D0", "[SL+1..LastEntry] : Downstream Suffix (Reverse SRH-ACK)"),
    ]
    for lx, ly, lcol, ltxt in legend_items:
        rect = Rectangle((lx, ly), 0.018, 0.020, facecolor=lcol, edgecolor="#334155", lw=1.0)
        ax.add_patch(rect)
        ax.text(lx + 0.024, ly + 0.010, ltxt, ha="left", va="center", fontsize=8.1, fontweight="bold", color="#1E293B")

    fig.tight_layout(pad=0.2)
    fig.savefig(FIG_DIR / "fig2_srh_pointer_mechanism.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig2_srh_pointer_mechanism.pdf", bbox_inches="tight")
    plt.close(fig)


def draw_fig3_algorithm_flowchart() -> None:
    """Generate Fig. 3: INC-SRv6 Router Packet Processing Algorithm Flowchart."""
    fig, ax = plt.subplots(figsize=(13.5, 7.2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(
        0.5,
        0.968,
        "INC-SRv6 Router Packet & SL Pointer Processing Algorithm Flowchart",
        ha="center",
        va="center",
        fontsize=13.2,
        fontweight="bold",
        color="#0F172A",
    )

    # 1. Start node
    add_box(
        ax, 0.26, 0.880, 0.48, 0.058,
        "Packet p Arrives or Originates at Router u   (Target d = SRH.segment_list[0])",
        fc="#F1F5F9", ec="#334155", lw=1.6, fontsize=9.5, fontweight="bold",
    )

    # 2. Stage 1 block
    add_box(
        ax, 0.14, 0.742, 0.72, 0.098,
        "Stage 1: Ingress SRH Suffix Learning\n"
        "• Reconcile active neighbor set N_u(t) and apply lazy exponential aging (τ = 8.0 s, 250 ms active DATA window)\n"
        "• Scan traversed suffix SRH.segment_list[SL+1 .. LastEntry] at hop distances h = 1, 2, …\n"
        "• Enforce (gen_id, mode, x_k) deduplication & shortest-hop protection; update w_u(x_k, v_prev) via α(h)",
        fc="#DBEAFE", ec="#1D4ED8", lw=1.6, fontsize=8.6, fontweight="bold",
    )
    add_arrow(ax, 0.50, 0.880, 0.50, 0.840)

    # 3. Decision: Reached Target?
    add_diamond(
        ax, 0.50, 0.630, 0.25, 0.088,
        "Local Target Reached?\n(SL == 0 or u == d)",
        fc="#FEF3C7", ec="#B45309", fontsize=8.7,
    )
    add_arrow(ax, 0.50, 0.742, 0.50, 0.674)

    # Right branch: Target reached (generous box height 0.118 so 5 lines fit cleanly)
    add_box(
        ax, 0.69, 0.571, 0.29, 0.118,
        "Endpoint Delivery / ACK Trigger\n"
        "• DATA: Deliver payload at D\n"
        "• First EXPLORE of gen_id at D:\n  Construct reversed SRH-ACK\n"
        "• SRH-ACK at Source S: Release DATA",
        fc="#E0F2FE", ec="#0369A1", lw=1.4, fontsize=8.1,
    )
    add_arrow(ax, 0.625, 0.630, 0.69, 0.630, label="Yes", ly=0.648)

    # 4. Decision: Packet Mode == SRH-ACK?
    add_diamond(
        ax, 0.50, 0.485, 0.25, 0.088,
        "Packet Mode ==\nSRH-ACK?",
        fc="#FEF3C7", ec="#B45309", fontsize=8.7,
    )
    add_arrow(ax, 0.50, 0.586, 0.50, 0.529, label="No", lx=0.522)

    # Right branch: Deterministic SRH-ACK pointer step
    add_box(
        ax, 0.69, 0.430, 0.29, 0.105,
        "Stage 3 (SRH-ACK Mode)\n"
        "Deterministic Pointer Reversal:\n"
        "SL ← SL − 1\n"
        "IPv6.DA ← SRH.segment_list[SL]\n"
        "(No routing table lookup)",
        fc="#F3E8FF", ec="#7E22CE", lw=1.5, fontsize=8.2, fontweight="bold",
    )
    add_arrow(ax, 0.625, 0.485, 0.69, 0.485, label="Yes", ly=0.502)

    # Left branch: Stage 2 (Forward EXPLORE / DATA)
    add_box(
        ax, 0.02, 0.415, 0.31, 0.128,
        "Stage 2: Confidence-Gated Next-Hop\nSelection & Bounded Cloning\n"
        "• Filter visited SIDs: C_u(d) = N_u(t) \\ V_visited\n"
        "• Suppress duplicate transit EXPLORE of gen_id\n"
        "• Evaluate confidence gate:\n  max_{v ∈ C_u(d)} w_u(d, v) > θ = 0.51 ?",
        fc="#DCFCE7", ec="#15803D", lw=1.6, fontsize=8.2, fontweight="bold",
    )
    add_arrow(ax, 0.375, 0.485, 0.33, 0.485, label="No (EXPLORE/DATA)", ly=0.512)

    # Stage 2 sub-branches: Confident vs Unconfident
    add_box(
        ax, 0.02, 0.240, 0.145, 0.115,
        "Confident (> 0.51)\n"
        "Select single best\nloop-free next hop:\n"
        "v* = argmax w_u(d,v)",
        fc="#ECFDF5", ec="#047857", lw=1.3, fontsize=7.9,
    )
    add_box(
        ax, 0.18, 0.240, 0.24, 0.115,
        "Unconfident (≤ 0.51 or d ∈ repair_u)\n"
        "• Source DATA: Buffer & emit EXPLORE\n"
        "• Relay DATA: Forward v* + EXPLORE\n"
        "• EXPLORE: Least-probed binary clone\n  (split_rem ← split_rem − 1, ≤ 4 leaves)",
        fc="#ECFDF5", ec="#047857", lw=1.3, fontsize=7.7,
    )
    add_arrow(ax, 0.092, 0.415, 0.092, 0.355, label="Yes", lx=0.070)
    add_arrow(ax, 0.25, 0.415, 0.25, 0.355, label="No", lx=0.270)

    # Stage 3 Forward Mode
    add_box(
        ax, 0.44, 0.240, 0.23, 0.115,
        "Stage 3: SL Pointer Advancement\n& Dynamic SID Write\n"
        "• Save pre-hop SRH snapshot\n"
        "• If v_next == d: Compact SRH, SL ← 0\n"
        "• Else: SL ← SL − 1,\n  SRH.segment_list[SL] ← SID(v_next)",
        fc="#F3E8FF", ec="#7E22CE", lw=1.6, fontsize=7.9, fontweight="bold",
    )
    add_arrow(ax, 0.092, 0.240, 0.44, 0.280, rad=0.12)
    add_arrow(ax, 0.42, 0.295, 0.44, 0.295)

    # Egress Link Check Diamond (shifted left to 0.51 so right arrow to Stage 4 has plenty of space)
    add_diamond(
        ax, 0.51, 0.095, 0.23, 0.095,
        "Egress Link Active?\n(u, v_next) ∈ E(t)",
        fc="#FFEDD5", ec="#C2410C", fontsize=8.6,
    )
    add_arrow(ax, 0.51, 0.240, 0.51, 0.143)
    add_arrow(ax, 0.835, 0.430, 0.59, 0.125, rad=-0.16)

    # Transmit success (Left of diamond)
    add_box(
        ax, 0.12, 0.052, 0.23, 0.085,
        "Enqueue & Serialize Packet\non Directed Link FIFO\n(10 Mbps, Q_max = 128)",
        fc="#DBEAFE", ec="#1D4ED8", lw=1.5, fontsize=8.5, fontweight="bold",
    )
    add_arrow(ax, 0.395, 0.095, 0.35, 0.095, label="Yes", ly=0.115)

    # Stage 4 Fast Failover (Right of diamond, starting at x=0.71)
    add_box(
        ax, 0.71, 0.025, 0.27, 0.145,
        "Stage 4: L3 Link-Down Fast Failover\n& Table Aging\n"
        "1. Zero w_u(d, v_fail) ← 0 & renormalize\n"
        "2. Mark d ∈ repair_u; restore SRH (SL++)\n"
        "3. Relay DATA / EXPLORE (split_rem=0):\n   Select alternate v_alt ∈ C_u(d) → Stage 3\n"
        "4. Source DATA: Buffer + bypass probe",
        fc="#FEE2E2", ec="#B91C1C", lw=1.6, fontsize=7.8, fontweight="bold",
    )
    add_arrow(ax, 0.625, 0.095, 0.71, 0.095, label="No (Link Down)", lx=0.665, ly=0.122, lcolor="#B91C1C", fontsize=7.8)
    # Loop back from Stage 4 to Stage 3
    add_arrow(ax, 0.75, 0.170, 0.67, 0.265, color="#B91C1C", lw=1.5, ls="--", rad=0.15, label="Rewrite v_alt", lx=0.76, ly=0.220, fontsize=8.0)

    fig.tight_layout(pad=0.2)
    fig.savefig(FIG_DIR / "fig3_algorithm_flowchart.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig3_algorithm_flowchart.pdf", bbox_inches="tight")
    plt.close(fig)


def draw_fig4_stage2_discovery() -> None:
    """Generate Fig. 4: Stage 2 Single-Pass Confidence Gate (a) & Bounded Binary Cloning (b)."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 4.5), gridspec_kw={"width_ratios": [1.08, 1.0]})

    # =========================================================================
    # Panel (a): Stage 2 Single-Pass Confidence Gate (theta = 0.51)
    # =========================================================================
    neighbors = ["Neighbor C\n(ACK Next Hop)", "Neighbor X", "Neighbor Y", "Neighbor Z"]
    prior_w = [0.25, 0.25, 0.25, 0.25]
    post_w = [0.764, 0.079, 0.079, 0.079]

    x = np.arange(len(neighbors))
    width = 0.34
    b1 = ax1.bar(x - width / 2, prior_w, width, label="Uniform Prior w_u(D, v) = 1/m (0.250)", color="#94A3B8", edgecolor="black", lw=0.7)
    b2 = ax1.bar(x + width / 2, post_w, width, label="After 1st SRH-ACK at h=2 (α(2) = 0.685)", color="#10B981", edgecolor="black", lw=0.7)

    ax1.axhline(0.51, color="#DC2626", linestyle="--", linewidth=1.8, label="Strict Confidence Gate θ = 0.51")
    ax1.annotate(
        "Single SRH-ACK crosses θ = 0.51\n(w+ = 0.764 > 0.51 in 1 RTT)\n→ Unlocks immediate DATA forwarding!",
        xy=(0 + width / 2, 0.764),
        xytext=(0.78, 0.58),
        arrowprops=dict(arrowstyle="->", color="#047857", lw=1.6),
        fontsize=8.5,
        fontweight="bold",
        color="#065F46",
        bbox=dict(boxstyle="round,pad=0.28", facecolor="#ECFDF5", edgecolor="#10B981"),
    )

    for bar in list(b1) + list(b2):
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2.0, h + 0.018, f"{h:.3f}", ha="center", va="bottom", fontsize=8.0, fontweight="bold")

    ax1.set_ylim(0, 1.05)
    ax1.set_xticks(x)
    ax1.set_xticklabels(neighbors, fontsize=8.6, fontweight="bold")
    ax1.set_ylabel("Normalized Routing Weight w_u(D, v)", fontsize=9.5, fontweight="bold")
    ax1.set_title("(a) Single-Pass Confidence Gate (θ = 0.51)", fontsize=10.5, fontweight="bold")
    ax1.legend(loc="upper right", fontsize=8.0, frameon=True)
    ax1.grid(True, linestyle="--", alpha=0.3)

    # =========================================================================
    # Panel (b): Stage 2 Least-Probed Bounded Binary Cloning Tree
    # =========================================================================
    ax2.set_xlim(0, 1)
    ax2.set_ylim(0, 1)
    ax2.axis("off")
    ax2.set_title("(b) Least-Probed Bounded Binary Cloning (split_rem: 2 → 1 → 0)", fontsize=10.5, fontweight="bold")

    add_box(
        ax2, 0.03, 0.80, 0.94, 0.14,
        "When max_{v ∈ C_u(d)} w_u(d, v) ≤ 0.51: Select K = min(2, |C_u(d)|) least-probed\n"
        "loop-free neighbors (ascending c_probe(d, v), tie-breaking by descending w_u(d, v))",
        fc="#EFF6FF", ec="#3B82F6", lw=1.2, fontsize=8.3, fontweight="bold", color="#1E3A8A",
    )

    # Tree diagram
    tree_nodes = [
        (0.50, 0.64, "Source S (Originate EXPLORE)\nsplit_rem = 2", "#DBEAFE", "#1D4ED8", 0.36, 0.11),
        (0.24, 0.38, "Relay A1 (1st Split)\nsplit_rem = 1", "#DCFCE7", "#15803D", 0.28, 0.10),
        (0.76, 0.38, "Relay A2 (1st Split)\nsplit_rem = 1", "#DCFCE7", "#15803D", 0.28, 0.10),
        (0.12, 0.11, "Leaf B1\nsplit_rem = 0\n(Single Hop)", "#F1F5F9", "#475569", 0.19, 0.12),
        (0.36, 0.11, "Leaf B2\nsplit_rem = 0\n(Single Hop)", "#F1F5F9", "#475569", 0.19, 0.12),
        (0.64, 0.11, "Leaf B3\nsplit_rem = 0\n(Single Hop)", "#F1F5F9", "#475569", 0.19, 0.12),
        (0.88, 0.11, "Leaf B4\nsplit_rem = 0\n(Single Hop)", "#F1F5F9", "#475569", 0.19, 0.12),
    ]
    for nx, ny, nlbl, nfc, nec, nw, nh in tree_nodes:
        add_box(ax2, nx - nw / 2.0, ny - nh / 2.0, nw, nh, nlbl, fc=nfc, ec=nec, lw=1.4, fontsize=8.0, fontweight="bold")

    edges = [
        (0, 1, "Clone 1"),
        (0, 2, "Clone 2"),
        (1, 3, "Clone 1.1"),
        (1, 4, "Clone 1.2"),
        (2, 5, "Clone 2.1"),
        (2, 6, "Clone 2.2"),
    ]
    for i, j, elbl in edges:
        x1, y1 = tree_nodes[i][0], tree_nodes[i][1] - tree_nodes[i][6] / 2.0
        x2, y2 = tree_nodes[j][0], tree_nodes[j][1] + tree_nodes[j][6] / 2.0
        add_arrow(ax2, x1, y1, x2, y2, color="#334155", lw=1.5, label=elbl, fontsize=7.5)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig4_stage2_discovery.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig4_stage2_discovery.pdf", bbox_inches="tight")
    plt.close(fig)


def draw_fig5_stage4_failover() -> None:
    """Generate Fig. 5: Stage 4 L3 Link-Down Pre-Hop SRH Snapshot Restoration & Lazy Aging."""
    fig, ax = plt.subplots(figsize=(13.2, 4.6))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(
        0.5,
        0.955,
        "Stage 4: L3 Link-Down Pre-Hop SRH Snapshot Restoration & Local Fast Failover",
        ha="center",
        va="center",
        fontsize=12.5,
        fontweight="bold",
        color="#0F172A",
    )

    # Left panel: Local Failover Topology + Lazy Aging Note
    add_box(ax, 0.015, 0.04, 0.36, 0.85, "", fc="#F8FAFC", ec="#94A3B8", lw=1.2)
    ax.text(0.195, 0.845, "(a) Local Egress Outage & Alternate Reroute", ha="center", va="center", fontsize=9.8, fontweight="bold", color="#0F172A")

    r_circle = Circle((0.095, 0.54), 0.052, facecolor="#DBEAFE", edgecolor="#1D4ED8", lw=2.0, zorder=4)
    vfail_circle = Circle((0.295, 0.72), 0.048, facecolor="#FEE2E2", edgecolor="#B91C1C", lw=2.0, zorder=4)
    valt_circle = Circle((0.295, 0.36), 0.048, facecolor="#DCFCE7", edgecolor="#15803D", lw=2.0, zorder=4)
    ax.add_patch(r_circle)
    ax.add_patch(vfail_circle)
    ax.add_patch(valt_circle)
    ax.text(0.095, 0.54, "Relay\nR", ha="center", va="center", fontsize=9.0, fontweight="bold", color="#1E3A8A", zorder=5)
    ax.text(0.295, 0.72, "v_fail", ha="center", va="center", fontsize=9.2, fontweight="bold", color="#991B1B", zorder=5)
    ax.text(0.295, 0.36, "v_alt", ha="center", va="center", fontsize=9.2, fontweight="bold", color="#166534", zorder=5)

    add_arrow(ax, 0.145, 0.575, 0.248, 0.69, color="#DC2626", lw=2.0, ls="--")
    ax.text(0.175, 0.710, "✗ Link Down\n(R, v_fail) ∉ E(t)", ha="center", va="center", fontsize=7.9, fontweight="bold", color="#DC2626")
    add_arrow(ax, 0.145, 0.505, 0.248, 0.39, color="#15803D", lw=2.2)
    ax.text(0.175, 0.365, "✓ Fast Failover\nto v_alt ∈ C_R(D)", ha="center", va="center", fontsize=7.9, fontweight="bold", color="#15803D")

    add_box(
        ax, 0.03, 0.07, 0.33, 0.19,
        "Lazy Exponential Table Aging:\n"
        "• Idle rows (Δt > 250 ms) relax toward 1/m:\n"
        "  w ← (1 − γ(Δt)) w + γ(Δt)/m  (τ = 8.0 s)\n"
        "• Zero background timer interrupts",
        fc="#FEF3C7", ec="#D97706", lw=1.1, fontsize=7.8, fontweight="bold", color="#78350F", ha="left",
    )

    # Right panel: 3-Step SRH Snapshot Restoration & Rewrite
    ax.text(0.69, 0.885, "(b) Pre-Hop SRH Snapshot Restoration & In-Flight Header Rewrite at Relay R", ha="center", va="center", fontsize=9.8, fontweight="bold", color="#0F172A")

    steps = [
        (
            0.60,
            "Step 1: Pre-Hop SRH Snapshot Saved Before Stage 3 Mutation",
            "SL = 14   |   IPv6.DA = R   |   w_R(D, v_fail) = 0.65,  w_R(D, v_alt) = 0.35",
            [("[0]=D", "#DBEAFE"), ("[1..13]=…", "#E2E8F0"), ("[14]*=R", "#FDE68A"), ("[15]=A", "#FECDD3"), ("[16]=S", "#FECDD3")],
            "#F8FAFC", "#64748B",
        ),
        (
            0.32,
            "Step 2: Failed Egress Attempt Toward Unreachable v_fail",
            "SL = 13   |   IPv6.DA = v_fail   →   Egress Check Triggers L3_NEXT_HOP_UNREACHABLE",
            [("[0]=D", "#DBEAFE"), ("[13]*=v_fail", "#FCA5A5"), ("[14]=R", "#FECDD3"), ("[15]=A", "#FECDD3"), ("[16]=S", "#FECDD3")],
            "#FEF2F2", "#DC2626",
        ),
        (
            0.04,
            "Step 3: Stage 4 Restores Snapshot (SL ← 14), Zeroes w(v_fail), Rewrites v_alt",
            "w_R(D, v_fail) ← 0, w_R(D, v_alt) ← 1.0  |  Restore SL=14 → Advance SL ← 13, Write v_alt",
            [("[0]=D", "#DBEAFE"), ("[13]*=v_alt", "#86EFAC"), ("[14]=R", "#FECDD3"), ("[15]=A", "#FECDD3"), ("[16]=S", "#FECDD3")],
            "#F0FDF4", "#16A34A",
        ),
    ]

    for sy, stitle, ssub, scells, sfc, sec in steps:
        add_box(ax, 0.40, sy, 0.585, 0.235, "", fc=sfc, ec=sec, lw=1.3, rounding=0.015)
        ax.text(0.415, sy + 0.200, stitle, ha="left", va="center", fontsize=8.5, fontweight="bold", color="#0F172A")
        ax.text(0.415, sy + 0.155, ssub, ha="left", va="center", fontsize=7.8, fontweight="bold", color=sec)
        cw = 0.555 / len(scells)
        for idx, (ctxt, ccol) in enumerate(scells):
            cx = 0.415 + idx * cw
            rect = Rectangle((cx, sy + 0.028), cw, 0.095, facecolor=ccol, edgecolor="#334155", lw=1.0, zorder=4)
            ax.add_patch(rect)
            ax.text(cx + cw / 2.0, sy + 0.075, ctxt, ha="center", va="center", fontsize=8.0, fontweight="bold", color="#0F172A", zorder=5)

    add_arrow(ax, 0.69, 0.60, 0.69, 0.555, color="#DC2626", lw=1.6)
    add_arrow(ax, 0.69, 0.32, 0.69, 0.275, color="#16A34A", lw=1.6)

    fig.tight_layout(pad=0.2)
    fig.savefig(FIG_DIR / "fig5_stage4_failover.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig5_stage4_failover.pdf", bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    draw_fig2_srh_mechanism()
    draw_fig3_algorithm_flowchart()
    draw_fig4_stage2_discovery()
    draw_fig5_stage4_failover()
    print("Generated clean vector mechanism, flowchart, and stage figures in", FIG_DIR)


if __name__ == "__main__":
    main()
