#!/usr/bin/env python3
"""Generate publication-grade evaluation figures (Fig. 3-6) for the INC-SRv6 paper."""

from __future__ import annotations

import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SUMMARY_PATH = ROOT / "results" / "campaign_summary.json"
FIG_DIR = ROOT / "paper" / "figures"


plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.labelweight": "bold",
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 8.5,
    "figure.dpi": 300,
    "savefig.dpi": 300,
    "pdf.fonttype": 42,
    "svg.fonttype": "none",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.28,
    "grid.linestyle": "--",
})


COLORS = {
    "INC-SRv6": "#0072B2",
    "INC-SRv6-uSID": "#009E73",
    "AODV-L3": "#D55E00",
    "AntHocNet-L3": "#CC79A7",
    "OSPF-SRv6": "#E69F00",
    "OLSR-L3": "#56B4E9",
    "Q-Routing-L3": "#7F7F7F",
    "INC-SRv6-OriginOnly": "#E69F00",
    "INC-SRv6-NoClone": "#56B4E9",
    "INC-SRv6-SmallStep": "#D55E00",
    "INC-SRv6-NoFastFailover": "#CC79A7",
}

MARKERS = {
    "INC-SRv6": "o",
    "INC-SRv6-uSID": "s",
    "AODV-L3": "^",
    "AntHocNet-L3": "D",
    "OSPF-SRv6": "v",
    "OLSR-L3": "P",
    "Q-Routing-L3": "X",
}


def get_metric(summary: dict, scenario: str, proto: str, metric: str) -> tuple[float, float]:
    entry = summary["scenarios"][scenario][proto][metric]
    mean = float(entry["mean"]) if entry["mean"] is not None else 0.0
    half = float(entry["ci95_halfwidth"]) if entry.get("ci95_halfwidth") is not None else 0.0
    return mean, half


def plot_fig3_mobility(summary: dict) -> None:
    scenarios = [
        ("S1_Cruise_15mps", 15),
        ("S2_Cruise_25mps", 25),
        ("S3_HighSpeed_35mps", 35),
        ("S4_Extreme_45mps", 45),
    ]
    speeds = [s[1] for s in scenarios]
    protos = [
        "INC-SRv6",
        "INC-SRv6-uSID",
        "AODV-L3",
        "AntHocNet-L3",
        "OSPF-SRv6",
        "OLSR-L3",
        "Q-Routing-L3",
    ]

    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.3))

    # Panel (a): PDR (%)
    ax = axes[0]
    for p in protos:
        means, cis = zip(*[get_metric(summary, sc, p, "pdr") for sc, _ in scenarios])
        means_pct = [m * 100.0 for m in means]
        cis_pct = [c * 100.0 for c in cis]
        lw = 2.4 if p.startswith("INC-SRv6") else 1.6
        ls = "--" if p == "INC-SRv6-uSID" else "-"
        ax.errorbar(
            speeds, means_pct, yerr=cis_pct, label=p,
            color=COLORS[p], marker=MARKERS[p], linewidth=lw, linestyle=ls,
            markersize=6, capsize=3
        )
    ax.set_title("(a) Packet Delivery Ratio vs. UAV Speed")
    ax.set_xlabel("Nominal UAV Speed (m/s)")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_xticks(speeds)
    ax.set_ylim(10, 100)

    # Panel (b): p95 End-to-End Delay (ms) on log scale
    ax = axes[1]
    for p in protos:
        means, cis = zip(*[get_metric(summary, sc, p, "p95_delay_ms") for sc, _ in scenarios])
        lw = 2.4 if p.startswith("INC-SRv6") else 1.6
        ls = "--" if p == "INC-SRv6-uSID" else "-"
        ax.plot(
            speeds, means, label=p,
            color=COLORS[p], marker=MARKERS[p], linewidth=lw, linestyle=ls,
            markersize=6
        )
    ax.set_yscale("log")
    ax.set_title("(b) 95th-Percentile Tail Delay (Log Scale)")
    ax.set_xlabel("Nominal UAV Speed (m/s)")
    ax.set_ylabel("p95 End-to-End Delay (ms)")
    ax.set_xticks(speeds)
    ax.set_ylim(1.0, 500.0)

    # Panel (c): Control Packets (thousands, log scale)
    ax = axes[2]
    for p in protos:
        means, _ = zip(*[get_metric(summary, sc, p, "control_packets") for sc, _ in scenarios])
        means_k = [m / 1000.0 for m in means]
        lw = 2.4 if p.startswith("INC-SRv6") else 1.6
        ls = "--" if p == "INC-SRv6-uSID" else "-"
        ax.plot(
            speeds, means_k, label=p,
            color=COLORS[p], marker=MARKERS[p], linewidth=lw, linestyle=ls,
            markersize=6
        )
    ax.set_yscale("log")
    ax.set_title("(c) Total Control Transmissions (Log Scale)")
    ax.set_xlabel("Nominal UAV Speed (m/s)")
    ax.set_ylabel("Control Packets (×10³)")
    ax.set_xticks(speeds)
    ax.legend(loc="center left", bbox_to_anchor=(1.02, 0.5), frameon=True)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig3_mobility_scaling.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig3_mobility_scaling.pdf", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig3_mobility_scaling.svg", bbox_inches="tight")
    plt.close(fig)


def plot_fig4_fault_resilience(summary: dict) -> None:
    fault_scenarios = [
        ("S5_SingleHubFault_10pct", "S5: Hub\n10%"),
        ("S6_SingleHubFault_20pct", "S6: Hub\n20%"),
        ("S7_SingleAreaFault_20pct", "S7: Area\n20%"),
        ("S8_RepeatedChurn_10pct", "S8: Churn\n10%"),
        ("S9_RepeatedChurn_20pct", "S9: Churn\n20%"),
        ("S10_HighSpeed_Churn_20pct", "S10: 35m/s\n+Churn 20%"),
    ]
    protos = [
        "INC-SRv6",
        "INC-SRv6-uSID",
        "AODV-L3",
        "AntHocNet-L3",
        "OSPF-SRv6",
        "OLSR-L3",
        "Q-Routing-L3",
    ]

    fig, axes = plt.subplots(1, 2, figsize=(14.0, 4.6), gridspec_kw={"width_ratios": [1.45, 1.0]})

    # Panel (a): Grouped Bar Chart of PDR across S5-S10
    ax = axes[0]
    x = np.arange(len(fault_scenarios))
    width = 0.11
    offsets = (np.arange(len(protos)) - (len(protos) - 1) / 2.0) * width

    for idx, p in enumerate(protos):
        means, cis = zip(*[get_metric(summary, sc, p, "pdr") for sc, _ in fault_scenarios])
        means_pct = [m * 100.0 for m in means]
        cis_pct = [c * 100.0 for c in cis]
        ax.bar(
            x + offsets[idx], means_pct, width=width, yerr=cis_pct,
            label=p, color=COLORS[p], edgecolor="black", linewidth=0.4, capsize=2
        )
    ax.set_title("(a) Packet Delivery Ratio Under Relay Faults & Repeated Churn (S5–S10)")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_xticks(x)
    ax.set_xticklabels([label for _, label in fault_scenarios])
    ax.set_ylim(0, 118)
    ax.legend(ncol=4, loc="upper center", frameon=True, fontsize=8.0)

    # Panel (b): Post-Fault Recovery Time (s) with Censored Event Rate Annotations
    ax = axes[1]
    rec_protos = [
        "INC-SRv6",
        "INC-SRv6-uSID",
        "AODV-L3",
        "AntHocNet-L3",
        "OSPF-SRv6",
        "OLSR-L3",
        "Q-Routing-L3",
    ]
    y_pos = np.arange(len(rec_protos))
    s10_means = []
    s10_cis = []
    s10_cens = []
    for p in rec_protos:
        p_dict = summary["scenarios"]["S10_HighSpeed_Churn_20pct"][p]
        entry = p_dict["recovery_s_observed"]
        s10_means.append(float(entry["mean"]))
        s10_cis.append(float(entry["ci95_halfwidth"]) if entry.get("ci95_halfwidth") else 0.0)
        s10_cens.append((int(p_dict["recovery_censored"]), int(p_dict["recovery_fault_events"])))

    bars = ax.barh(
        y_pos, s10_means, xerr=s10_cis,
        color=[COLORS[p] for p in rec_protos], edgecolor="black", linewidth=0.6, capsize=3, height=0.58
    )
    ax.invert_yaxis()
    ax.set_yticks(y_pos)
    ax.set_yticklabels(rec_protos)
    ax.set_xlabel("Cohort Recovery Time in S10 (s) [Lower is Better]")
    ax.set_title("(b) Post-Outage Recovery Time & Censoring (S10)")
    ax.set_xlim(0, 9.2)

    for bar, (cens, tot), val, ci in zip(bars, s10_cens, s10_means, s10_cis):
        status = f"{val:.2f}s ({cens}/{tot} censored)"
        ax.text(
            val + ci + 0.15, bar.get_y() + bar.get_height() / 2.0,
            status, va="center", ha="left", fontsize=8.2, fontweight="bold" if cens == 0 else "normal"
        )

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig4_fault_resilience.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig4_fault_resilience.pdf", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig4_fault_resilience.svg", bbox_inches="tight")
    plt.close(fig)


def plot_fig5_overhead_usid(summary: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(13.2, 4.4))

    # Panel (a): Control Byte Overhead comparison (Standard 128-bit SID vs 32-bit uSID vs Baselines)
    ax = axes[0]
    scen_list = [
        ("S1_Cruise_15mps", "S1\n(15m/s)"),
        ("S2_Cruise_25mps", "S2\n(25m/s)"),
        ("S3_HighSpeed_35mps", "S3\n(35m/s)"),
        ("S4_Extreme_45mps", "S4\n(45m/s)"),
        ("S10_HighSpeed_Churn_20pct", "S10\n(35m/s+Churn)"),
    ]
    compare_protos = ["INC-SRv6", "INC-SRv6-uSID", "AODV-L3", "OSPF-SRv6"]
    x = np.arange(len(scen_list))
    width = 0.19
    offsets = (np.arange(len(compare_protos)) - 1.5) * width

    for idx, p in enumerate(compare_protos):
        means, cis = zip(*[get_metric(summary, sc, p, "control_bytes") for sc, _ in scen_list])
        means_mb = [m / 1e6 for m in means]
        cis_mb = [c / 1e6 for c in cis]
        ax.bar(
            x + offsets[idx], means_mb, width=width, yerr=cis_mb,
            label=p, color=COLORS[p], edgecolor="black", linewidth=0.5, capsize=2
        )

    # Annotate uSID reduction percentage on S10
    inc_s10 = get_metric(summary, "S10_HighSpeed_Churn_20pct", "INC-SRv6", "control_bytes")[0] / 1e6
    usid_s10 = get_metric(summary, "S10_HighSpeed_Churn_20pct", "INC-SRv6-uSID", "control_bytes")[0] / 1e6
    reduction = (1.0 - usid_s10 / inc_s10) * 100.0
    ax.annotate(
        f"−{reduction:.1f}%\nbytes",
        xy=(4 + offsets[1], usid_s10 + 1.5),
        xytext=(3.55, 42.0),
        arrowprops=dict(arrowstyle="->", color="#009E73", lw=1.5),
        fontsize=8.5, fontweight="bold", color="#009E73", ha="center"
    )

    ax.set_title("(a) On-Wire Control Volume & Compact 4-Byte uSID Stride")
    ax.set_ylabel("Total Control Traffic Volume (MB)")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in scen_list])
    ax.set_ylim(0, 102)
    ax.legend(loc="upper left", frameon=True)

    # Panel (b): PDR vs p95 Delay Trade-off in S10
    ax = axes[1]
    all_main = [
        "INC-SRv6",
        "INC-SRv6-uSID",
        "AODV-L3",
        "AntHocNet-L3",
        "OSPF-SRv6",
        "OLSR-L3",
        "Q-Routing-L3",
    ]
    for p in all_main:
        pdr, _ = get_metric(summary, "S10_HighSpeed_Churn_20pct", p, "pdr")
        p95, _ = get_metric(summary, "S10_HighSpeed_Churn_20pct", p, "p95_delay_ms")
        cbytes, _ = get_metric(summary, "S10_HighSpeed_Churn_20pct", p, "control_bytes")
        size = max(70.0, min(420.0, (cbytes / 1e6) * 2.5))
        ax.scatter(
            p95, pdr * 100.0, s=size, color=COLORS[p], marker=MARKERS[p],
            edgecolor="black", linewidth=0.9, label=f"{p} ({cbytes/1e6:.1f} MB)", zorder=4
        )

    ax.set_xscale("log")
    ax.set_xlim(1.2, 620.0)
    ax.set_ylim(8.0, 103.0)
    ax.set_xlabel("p95 End-to-End Delay in S10 (ms, Log Scale) [Lower is Better]")
    ax.set_ylabel("Packet Delivery Ratio in S10 (%) [Higher is Better]")
    ax.set_title("(b) Delivery vs. Tail Latency Trade-Off in S10")
    leg = ax.legend(
        loc="lower right", frameon=True, framealpha=0.94, fontsize=7.6,
        labelspacing=0.45, handletextpad=0.6, borderpad=0.5
    )
    for handle in leg.legend_handles:
        handle.set_sizes([48.0])

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig5_overhead_usid.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig5_overhead_usid.pdf", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig5_overhead_usid.svg", bbox_inches="tight")
    plt.close(fig)


def plot_fig6_ablation(summary: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(14.2, 4.6))

    # Panel (a): Paired PDR Gain of Full INC-SRv6 over Ablated Variants across key scenarios
    ax = axes[0]
    scen_keys = [
        ("S1_Cruise_15mps", "S1 (15m/s)"),
        ("S3_HighSpeed_35mps", "S3 (35m/s)"),
        ("S4_Extreme_45mps", "S4 (45m/s)"),
        ("S7_SingleAreaFault_20pct", "S7 (Area 20%)"),
        ("S10_HighSpeed_Churn_20pct", "S10 (35m/s+Churn)"),
    ]
    ablations = [
        ("INC-SRv6-OriginOnly", "vs. OriginOnly (No Suffix)"),
        ("INC-SRv6-NoClone", "vs. NoClone (No Split)"),
        ("INC-SRv6-SmallStep", "vs. SmallStep (Sub-0.51 Step)"),
        ("INC-SRv6-NoFastFailover", "vs. NoFastFailover (No Stage 4)"),
    ]
    x = np.arange(len(scen_keys))
    width = 0.19
    offsets = (np.arange(len(ablations)) - 1.5) * width

    for idx, (ab_key, ab_label) in enumerate(ablations):
        diffs = []
        cis = []
        for sc, _ in scen_keys:
            comp = summary["paired_proposed_minus_comparator"][sc][ab_key]["pdr"]
            diffs.append(float(comp["mean"]) * 100.0)
            cis.append(float(comp["ci95_halfwidth"]) * 100.0)
        ax.bar(
            x + offsets[idx], diffs, width=width, yerr=cis,
            label=ab_label, color=COLORS[ab_key], edgecolor="black", linewidth=0.5, capsize=2
        )

    ax.set_title("(a) Paired ΔPDR Advantage of Full INC-SRv6 Over Ablations")
    ax.set_ylabel("Paired ΔPDR (Percentage Points ± 95% CI)")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in scen_keys])
    ax.set_ylim(0, 92)
    ax.legend(
        ncol=2, loc="upper center", frameon=True, fontsize=7.5,
        columnspacing=1.0, handletextpad=0.5, borderpad=0.45
    )

    # Panel (b): S10 Absolute PDR and p95 Delay across all INC-SRv6 Variants
    ax = axes[1]
    variants = [
        ("INC-SRv6", "INC-SRv6\n(Full)"),
        ("INC-SRv6-uSID", "uSID\n(4B Stride)"),
        ("INC-SRv6-NoClone", "NoClone\n(Stage 2)"),
        ("INC-SRv6-OriginOnly", "OriginOnly\n(Stage 1)"),
        ("INC-SRv6-SmallStep", "SmallStep\n(Stage 2)"),
        ("INC-SRv6-NoFastFailover", "NoFastFailover\n(Stage 4)"),
    ]
    vx = np.arange(len(variants))
    pdrs = []
    pdr_cis = []
    p95s = []
    for vkey, _ in variants:
        m, c = get_metric(summary, "S10_HighSpeed_Churn_20pct", vkey, "pdr")
        pdrs.append(m * 100.0)
        pdr_cis.append(c * 100.0)
        d, _ = get_metric(summary, "S10_HighSpeed_Churn_20pct", vkey, "p95_delay_ms")
        p95s.append(d)

    bars = ax.bar(
        vx, pdrs, width=0.48, yerr=pdr_cis,
        color=[COLORS[vk] for vk, _ in variants], edgecolor="black", linewidth=0.6, capsize=3
    )
    ax.set_title("(b) Variant Performance Breakdown in S10 (High-Speed + Churn)")
    ax.set_ylabel("Packet Delivery Ratio in S10 (%)")
    ax.set_xticks(vx)
    ax.set_xticklabels([lbl for _, lbl in variants])
    ax.set_ylim(0, 112)

    for bar, pdr_val, p95_val in zip(bars, pdrs, p95s):
        ax.text(
            bar.get_x() + bar.get_width() / 2.0,
            pdr_val + 2.8,
            f"{pdr_val:.1f}%\n(p95: {p95_val:.1f} ms)",
            ha="center", va="bottom", fontsize=7.0, fontweight="bold"
        )

    fig.tight_layout()
    fig.savefig(FIG_DIR / "fig6_ablation_study.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig6_ablation_study.pdf", bbox_inches="tight")
    fig.savefig(FIG_DIR / "fig6_ablation_study.svg", bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    with SUMMARY_PATH.open("r", encoding="utf-8") as fh:
        summary = json.load(fh)
    plot_fig3_mobility(summary)
    plot_fig4_fault_resilience(summary)
    plot_fig5_overhead_usid(summary)
    plot_fig6_ablation(summary)
    print("Generated Fig. 3-6 in", FIG_DIR)


if __name__ == "__main__":
    main()
