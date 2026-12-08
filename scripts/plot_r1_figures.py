#!/usr/bin/env python3
"""Generate publication-grade Round-1 Major Revision figures (Fig. 7-10) for INC-SRv6."""

from __future__ import annotations

import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
BASE_SUMMARY = ROOT / "results" / "campaign_summary.json"
R1_L3_SUMMARY = ROOT / "results" / "issue-1" / "l3_r1" / "r1_l3_summary.json"
NS3_SUMMARY = ROOT / "results" / "issue-1" / "ns3_wireless" / "ns3_wireless_summary.json"
C99_BENCH = ROOT / "results" / "issue-1" / "dataplane" / "c99_microbenchmark.json"
PY_BENCH = ROOT / "results" / "microbenchmark.json"
FIG_DIR = ROOT / "paper" / "figures"


plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9.5,
    "axes.titlesize": 10.5,
    "axes.titleweight": "bold",
    "axes.labelsize": 9.5,
    "axes.labelweight": "bold",
    "xtick.labelsize": 8.5,
    "ytick.labelsize": 8.5,
    "legend.fontsize": 8.0,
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

PALETTE = {
    "Oracle": "#222222",
    "INC-SRv6": "#0072B2",
    "INC-SRv6-uSID": "#009E73",
    "INC-SRv6-LQ": "#005A8D",
    "INC-SRv6-BFD150": "#4E9A06",
    "INC-SRv6-BFD300": "#8AE234",
    "AODV-LR": "#E69F00",
    "AODV": "#D55E00",
    "80211s": "#CC79A7",
    "OLSR-Fast": "#56B4E9",
    "OLSR": "#7F7F7F",
    "OSPF": "#B8860B",
    "QRouting": "#8C564B",
    "QFANET": "#17BECF",
    "AntHocNet": "#9467BD",
}


def save_all(fig, stem: str) -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_DIR / f"{stem}.pdf", bbox_inches="tight")
    fig.savefig(FIG_DIR / f"{stem}.png", bbox_inches="tight")
    fig.savefig(FIG_DIR / f"{stem}.svg", bbox_inches="tight")
    plt.close(fig)


def plot_fig7_ns3_wireless(ns3: dict) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(13.6, 8.2))

    # Panel (a): Grouped bar chart of PDR across S1, S3, S10 in ns-3.47
    ax = axes[0, 0]
    sc_list = [
        ("S1_Cruise_15mps", "S1\n(15 m/s)"),
        ("S3_HighSpeed_35mps", "S3\n(35 m/s)"),
        ("S10_HighSpeed_Churn_20pct", "S10\n(35 m/s + Churn)"),
    ]
    protos = [
        ("INC-SRv6", "INC-SRv6", PALETTE["INC-SRv6"]),
        ("INC-SRv6-uSID", "INC-SRv6-uSID", PALETTE["INC-SRv6-uSID"]),
        ("INC-SRv6-LQ", "INC-SRv6-LQ", PALETTE["INC-SRv6-LQ"]),
        ("INC-SRv6-BFD150", "INC-SRv6 (BFD-200ms)", PALETTE["INC-SRv6-BFD150"]),
        ("DSR", "DSR (Salvage)", "#9467BD"),
        ("AODV-LR", "AODV-LR (Tuned)", PALETTE["AODV-LR"]),
        ("AODV", "AODV (Default)", PALETTE["AODV"]),
        ("80211s", "IEEE 802.11s (HWMP)", PALETTE["80211s"]),
        ("OLSR-Fast", "OLSR-Fast", PALETTE["OLSR-Fast"]),
    ]
    x = np.arange(len(sc_list))
    w = 0.088
    offs = (np.arange(len(protos)) - (len(protos) - 1) / 2.0) * w
    for idx, (pk, lbl, col) in enumerate(protos):
        means = [100.0 * ns3["scenarios"][sc][pk]["pdr"]["mean"] for sc, _ in sc_list]
        cis = [100.0 * (ns3["scenarios"][sc][pk]["pdr"]["ci95_halfwidth"] or 0.0) for sc, _ in sc_list]
        ax.bar(x + offs[idx], means, width=w, yerr=cis, label=lbl, color=col,
               edgecolor="black", linewidth=0.35, capsize=1.8)
    ax.set_title("(a) Wireless PDR Under 802.11a + Nakagami-m Fading")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_xticks(x)
    ax.set_xticklabels([lbl for _, lbl in sc_list])
    ax.set_ylim(0, 128)
    ax.legend(ncol=3, loc="upper center", fontsize=6.8, frameon=True)

    # Panel (b): S10 Wireless p95 Delay vs Total PHY Air-Time
    ax = axes[0, 1]
    s10 = ns3["scenarios"]["S10_HighSpeed_Churn_20pct"]
    scatter_items = [
        ("INC-SRv6", "INC-SRv6", "o", PALETTE["INC-SRv6"]),
        ("INC-SRv6-uSID", "INC-SRv6-uSID", "s", PALETTE["INC-SRv6-uSID"]),
        ("INC-SRv6-LQ", "INC-SRv6-LQ", "P", PALETTE["INC-SRv6-LQ"]),
        ("INC-SRv6-BFD150", "BFD-200ms", "v", PALETTE["INC-SRv6-BFD150"]),
        ("INC-SRv6-BFD300", "BFD-400ms", "<", "#6A994E"),
        ("DSR", "DSR", "p", "#9467BD"),
        ("AODV-LR", "AODV-LR", "^", PALETTE["AODV-LR"]),
        ("AODV", "AODV", "D", PALETTE["AODV"]),
        ("80211s", "IEEE 802.11s", "X", PALETTE["80211s"]),
        ("OLSR-Fast", "OLSR-Fast", "*", PALETTE["OLSR-Fast"]),
    ]
    for pk, lbl, mk, col in scatter_items:
        if pk not in s10:
            continue
        air = s10[pk]["phy_airtime_s"]["mean"]
        p95 = max(0.5, s10[pk]["p95_delay_ms"]["mean"])
        pdr = 100.0 * s10[pk]["pdr"]["mean"]
        ax.scatter(air, p95, s=max(45, pdr * 1.4), color=col, marker=mk, edgecolor="black", linewidth=0.6, zorder=4, label=f"{lbl} ({pdr:.1f}%)")
    ax.set_yscale("log")
    ax.set_title("(b) S10 Tail Delay vs. Cumulative PHY Air-Time")
    ax.set_xlabel("Cumulative Swarm PHY Air-Time Over 50 s (s)")
    ax.set_ylabel("p95 End-to-End Delay (ms, Log Scale)")
    ax.legend(ncol=2, loc="best", fontsize=7.0, frameon=True)

    # Panel (c): 3D FANET Speed-Sweep Calibration Curve (5..45 m/s)
    ax = axes[1, 0]
    speeds = [5, 15, 25, 35, 45]
    cal_protos = [
        ("INC-SRv6", "INC-SRv6", "o", "-", PALETTE["INC-SRv6"]),
        ("INC-SRv6-uSID", "INC-SRv6-uSID", "s", "--", PALETTE["INC-SRv6-uSID"]),
        ("DSR", "DSR", "p", "-", "#9467BD"),
        ("AODV-LR", "AODV-LR", "^", "-", PALETTE["AODV-LR"]),
        ("AODV", "AODV", "v", "-.", PALETTE["AODV"]),
        ("80211s", "IEEE 802.11s", "X", "-", PALETTE["80211s"]),
        ("OLSR", "OLSR", "D", ":", PALETTE["OLSR"]),
    ]
    for pk, lbl, mk, ls, col in cal_protos:
        ys, es = [], []
        for sp in speeds:
            sc_k = f"FANET36_{sp}mps"
            ys.append(100.0 * ns3["scenarios"][sc_k][pk]["pdr"]["mean"])
            es.append(100.0 * (ns3["scenarios"][sc_k][pk]["pdr"]["ci95_halfwidth"] or 0.0))
        ax.errorbar(speeds, ys, yerr=es, label=lbl, color=col, marker=mk, linestyle=ls,
                    linewidth=1.9 if pk.startswith("INC") else 1.4, markersize=5.5, capsize=2.5)
    ax.set_title("(c) 3D FANET Speed-Scaling Calibration")
    ax.set_xlabel("Mean UAV Flight Speed (m/s)")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_xticks(speeds)
    ax.set_ylim(15, 102)
    ax.legend(ncol=2, loc="lower left", fontsize=7.2, frameon=True)

    # Panel (d): S10 Wireless Offered-Load Sweep (2.5, 5, 10, 20 pkts/s/flow)
    ax = axes[1, 1]
    rates = [2.5, 5.0, 10.0, 20.0]
    rate_keys = [
        "S10_HighSpeed_Churn_20pct",
        "S10_Load_5pps",
        "S10_Load_10pps",
        "S10_Load_20pps",
    ]
    load_protos = [
        ("INC-SRv6-uSID", "INC-SRv6-uSID", "s", "--", PALETTE["INC-SRv6-uSID"]),
        ("INC-SRv6", "INC-SRv6", "o", "-", PALETTE["INC-SRv6"]),
        ("OLSR-Fast", "OLSR-Fast", "*", ":", PALETTE["OLSR-Fast"]),
        ("DSR", "DSR", "p", "-", "#9467BD"),
        ("AODV", "AODV", "v", "-.", PALETTE["AODV"]),
        ("80211s", "IEEE 802.11s", "X", "-", PALETTE["80211s"]),
        ("AODV-LR", "AODV-LR", "^", "-", PALETTE["AODV-LR"]),
    ]
    for pk, lbl, mk, ls, col in load_protos:
        if not all(rk in ns3["scenarios"] and pk in ns3["scenarios"][rk] for rk in rate_keys):
            continue
        ys = [100.0 * ns3["scenarios"][rk][pk]["pdr"]["mean"] for rk in rate_keys]
        es = [100.0 * (ns3["scenarios"][rk][pk]["pdr"]["ci95_halfwidth"] or 0.0) for rk in rate_keys]
        ax.errorbar(rates, ys, yerr=es, label=lbl, color=col, marker=mk, linestyle=ls,
                    linewidth=1.9 if pk.startswith("INC") else 1.4, markersize=5.5, capsize=2.5)
    ax.set_xscale("log", base=2)
    ax.set_xticks(rates)
    ax.set_xticklabels(["2.5\n(61 kbps)", "5\n(123 kbps)", "10\n(246 kbps)", "20\n(492 kbps)"])
    ax.set_title("(d) S10 Wireless Offered-Load Scaling")
    ax.set_xlabel("Per-Flow Packet Rate (pkts/s; Aggregate Payload)")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_ylim(15, 102)
    ax.legend(ncol=2, loc="lower left", fontsize=7.0, frameon=True)

    fig.tight_layout()
    save_all(fig, "fig7_ns3_wireless_validation")


def plot_fig8_upper_bound_and_sweeps(base: dict, r1: dict) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15.2, 4.4))
    suite_a = r1["aggregated"]["suite_a"]

    # Panel (a): Avoidable loss, Oracle upper bound, Local Salvaging, and Q-FANET across S1, S3, S4, S7, S10
    ax = axes[0]
    scs = [
        ("S1_Cruise_15mps", "S1"),
        ("S3_HighSpeed_35mps", "S3"),
        ("S4_Extreme_45mps", "S4"),
        ("S7_SingleAreaFault_20pct", "S7"),
        ("S10_HighSpeed_Churn_20pct", "S10"),
    ]
    comp_items = [
        ("Oracle-LocalReroute", "Oracle Local-Reroute Bound", PALETTE["Oracle"], "suite_a"),
        ("INC-SRv6-LQ", "INC-SRv6-LQ (Delay/RSSI)", PALETTE["INC-SRv6-LQ"], "suite_a"),
        ("INC-SRv6-Diag", "INC-SRv6 (Proposed)", PALETTE["INC-SRv6"], "suite_a"),
        ("AODV-LocalRepair", "AODV-LocalRepair (Salvage)", PALETTE["AODV-LR"], "suite_a"),
        ("AODV-L3", "AODV (Source RERR)", PALETTE["AODV"], "base"),
        ("Q-FANET", "Q-FANET (Q-learning+)", PALETTE["QFANET"], "suite_a"),
    ]
    x = np.arange(len(scs))
    w = 0.13
    offs = (np.arange(len(comp_items)) - (len(comp_items) - 1) / 2.0) * w
    for idx, (pk, lbl, col, src) in enumerate(comp_items):
        vals = []
        errs = []
        for sc, _ in scs:
            d = suite_a[sc][pk] if src == "suite_a" else base["scenarios"][sc][pk]
            vals.append(100.0 * d["pdr"]["mean"])
            errs.append(100.0 * (d["pdr"]["ci95_halfwidth"] or 0.0))
        ax.bar(x + offs[idx], vals, width=w, yerr=errs, label=lbl, color=col,
               edgecolor="black", linewidth=0.4, capsize=1.8)
    ax.set_title("(a) Delivery vs. Oracle Bound, Salvaging & Q-FANET")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_xticks(x)
    ax.set_xticklabels([l for _, l in scs])
    ax.set_ylim(35, 122)
    ax.legend(ncol=2, loc="upper center", fontsize=6.4, frameon=True)

    # Panel (b): Tail Latency (p95 ms) attribution across S1, S3, S4, S7, S10
    ax = axes[1]
    for idx, (pk, lbl, col, src) in enumerate(comp_items):
        vals = []
        for sc, _ in scs:
            d = suite_a[sc][pk] if src == "suite_a" else base["scenarios"][sc][pk]
            vals.append(d["p95_delay_ms"]["mean"])
        ax.plot([l for _, l in scs], vals, marker="o", linewidth=2.0 if "INC" in pk else 1.5,
                linestyle="--" if "Oracle" in pk else "-", color=col, label=lbl)
    ax.set_yscale("log")
    ax.set_title("(b) p95 Tail-Delay Attribution (Log Scale)")
    ax.set_ylabel("p95 End-to-End Delay (ms)")
    ax.set_ylim(1.5, 450.0)
    ax.legend(loc="upper left", fontsize=6.6, frameon=True)

    # Panel (c): Six-Baseline Hyperparameter Sweep Pareto Curves in S10
    ax = axes[2]
    sb = r1["aggregated"]["suite_b_baselines"]["S10_HighSpeed_Churn_20pct"]
    families = [
        ("OLSR Sweep", ["OLSR_slow200", "OLSR_def100", "OLSR_med050", "OLSR_fast025"], "P", PALETTE["OLSR-Fast"]),
        ("OSPF-SRv6 Sweep", ["OSPF_slow200", "OSPF_def100", "OSPF_med050", "OSPF_fast025"], "v", PALETTE["OSPF"]),
        ("AODV Sweep", ["AODV_cd100", "AODV_def050", "AODV_cd015", "AODV_cd005"], "^", PALETTE["AODV"]),
        ("Q-Routing Sweep", ["QRouting_def", "QRouting_pess", "QRouting_bcn06", "QRouting_bcn08"], "X", PALETTE["QRouting"]),
        ("Q-FANET Sweep", ["QFANET_slow100", "QFANET_def050", "QFANET_fast025", "QFANET_aggr025"], "s", PALETTE["QFANET"]),
        ("AntHocNet Sweep", ["Ant_slow40", "Ant_def20", "Ant_med10", "Ant_fast05"], "D", PALETTE["AntHocNet"]),
    ]
    for flbl, keys, mk, col in families:
        if not all(k in sb for k in keys):
            continue
        xs = [sb[k]["control_bytes"]["mean"] / 1e6 for k in keys]
        ys = [100.0 * sb[k]["pdr"]["mean"] for k in keys]
        ax.plot(xs, ys, marker=mk, color=col, linewidth=1.5, markersize=5.2, label=flbl)
    # Add AODV-LocalRepair, INC-SRv6, and INC-SRv6-uSID reference points
    lr_d = suite_a["S10_HighSpeed_Churn_20pct"]["AODV-LocalRepair"]
    inc_d = base["scenarios"]["S10_HighSpeed_Churn_20pct"]["INC-SRv6"]
    usid_d = base["scenarios"]["S10_HighSpeed_Churn_20pct"]["INC-SRv6-uSID"]
    ax.scatter([lr_d["control_bytes"]["mean"] / 1e6], [100.0 * lr_d["pdr"]["mean"]],
               s=85, marker="p", color=PALETTE["AODV-LR"], edgecolor="black", zorder=5, label="AODV-LocalRepair")
    ax.scatter([inc_d["control_bytes"]["mean"] / 1e6], [100.0 * inc_d["pdr"]["mean"]],
               s=100, marker="o", color=PALETTE["INC-SRv6"], edgecolor="black", zorder=6, label="INC-SRv6 (128b)")
    ax.scatter([usid_d["control_bytes"]["mean"] / 1e6], [100.0 * usid_d["pdr"]["mean"]],
               s=110, marker="*", color=PALETTE["INC-SRv6-uSID"], edgecolor="black", zorder=6, label="INC-SRv6-uSID")
    ax.set_xscale("log")
    ax.set_title("(c) S10 Baseline Parameter Sweeps (PDR vs. MB)")
    ax.set_xlabel("Control Volume Over 50 s (MB, Log Scale)")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_ylim(10, 100)
    ax.legend(loc="lower right", fontsize=6.3, frameon=True)

    fig.tight_layout()
    save_all(fig, "fig8_upper_bound_and_baseline_sweeps")


def plot_fig9_sensitivity(r1: dict) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.3))

    # Panel (a): Confidence threshold theta sweep (S10)
    ax = axes[0]
    thetas = [0.35, 0.45, 0.51, 0.60, 0.70]
    cal = r1["aggregated"]["suite_c_theta_calibrated"]["S10_HighSpeed_Churn_20pct"]
    fix = r1["aggregated"]["suite_c_theta_fixed_alpha"]["S10_HighSpeed_Churn_20pct"]
    y_cal = [100.0 * cal[f"theta_{t:.2f}_cal"]["pdr"]["mean"] for t in thetas]
    e_cal = [100.0 * (cal[f"theta_{t:.2f}_cal"]["pdr"]["ci95_halfwidth"] or 0.0) for t in thetas]
    y_fix = [100.0 * fix[f"theta_{t:.2f}_fixed"]["pdr"]["mean"] for t in thetas]
    e_fix = [100.0 * (fix[f"theta_{t:.2f}_fixed"]["pdr"]["ci95_halfwidth"] or 0.0) for t in thetas]
    ax.errorbar(thetas, y_cal, yerr=e_cal, marker="o", linewidth=2.1, color=PALETTE["INC-SRv6"],
                capsize=3, label=r"Calibrated ($\theta_{\mathrm{floor}}=\theta+0.01$)")
    ax.errorbar(thetas, y_fix, yerr=e_fix, marker="s", linestyle="--", linewidth=1.7, color=PALETTE["AODV"],
                capsize=3, label=r"Fixed $\alpha(h)$ ($\theta_{\mathrm{floor}}=0.52$)")
    ax.axvline(0.50, color="#444444", linestyle=":", linewidth=1.2, label="Majority Uniqueness (0.50)")
    ax.set_title(r"(a) Confidence Threshold $\theta$ Sensitivity (S10)")
    ax.set_xlabel(r"Source Confidence Gate $\theta$")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_ylim(20, 100)
    ax.legend(loc="lower left", fontsize=7.2, frameon=True)

    # Panel (b): Decay constant tau sweep & oscillation/mis-selection diagnostics (S10)
    ax = axes[1]
    taus = [1, 2, 4, 8, 16, 32]
    tau_d = r1["aggregated"]["suite_c_tau"]["S10_HighSpeed_Churn_20pct"]
    pdrs = [100.0 * tau_d[f"tau_{t}s"]["pdr"]["mean"] for t in taus]
    oscs = [tau_d[f"tau_{t}s"]["route_oscillations"]["mean"] / 1000.0 for t in taus]
    miss = [tau_d[f"tau_{t}s"]["data_stale_misselections"]["mean"] / 1000.0 for t in taus]

    ax.plot(taus, pdrs, marker="o", linewidth=2.1, color=PALETTE["INC-SRv6"], label="PDR (%)")
    ax.set_xscale("log", base=2)
    ax.set_xticks(taus)
    ax.set_xticklabels([str(t) for t in taus])
    ax.set_xlabel(r"Weight Aging Time Constant $\tau$ (s)")
    ax.set_ylabel("Packet Delivery Ratio (%)", color=PALETTE["INC-SRv6"])
    ax.set_ylim(82, 97)

    ax2 = ax.twinx()
    ax2.spines["top"].set_visible(False)
    ax2.grid(False)
    ax2.plot(taus, oscs, marker="^", linestyle="--", linewidth=1.5, color=PALETTE["AODV"], label="Oscillations (×10³)")
    ax2.plot(taus, miss, marker="D", linestyle="-.", linewidth=1.5, color=PALETTE["80211s"], label="Stale Hits (×10³)")
    ax2.set_ylabel("Diagnostic Events per Run (×10³)", color="#444444")

    lines1, labels1 = ax.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax.legend(lines1 + lines2, labels1 + labels2, loc="lower center", fontsize=6.9, frameon=True)
    ax.set_title(r"(b) Aging $\tau$, Oscillation & Stale Next-Hop (S10)")

    # Panel (c): Constant-density swarm size scaling N in {50, 100, 200, 300}
    ax = axes[2]
    ns = [50, 100, 200, 300]
    sw = r1["aggregated"]["suite_c_swarm_n"]["S10_HighSpeed_Churn_20pct"]
    sw_items = [
        ("Oracle-LocalReroute", "Oracle Bound", "--", "o", PALETTE["Oracle"]),
        ("INC-SRv6", "INC-SRv6", "-", "o", PALETTE["INC-SRv6"]),
        ("INC-SRv6-uSID", "INC-SRv6-uSID", "--", "s", PALETTE["INC-SRv6-uSID"]),
        ("AODV-LocalRepair", "AODV-LocalRepair", "-", "^", PALETTE["AODV-LR"]),
        ("AODV-L3", "AODV-L3", "-.", "v", PALETTE["AODV"]),
        ("OLSR-L3", "OLSR-L3", ":", "D", PALETTE["OLSR"]),
    ]
    for pk, lbl, ls, mk, col in sw_items:
        ys = [100.0 * sw[f"N{n}_{pk}"]["pdr"]["mean"] for n in ns]
        es = [100.0 * (sw[f"N{n}_{pk}"]["pdr"]["ci95_halfwidth"] or 0.0) for n in ns]
        ax.errorbar(ns, ys, yerr=es, label=lbl, color=col, linestyle=ls, marker=mk,
                    linewidth=1.9 if "INC" in pk else 1.4, markersize=5.2, capsize=2.5)
    ax.set_title("(c) Swarm-Size Scalability at Constant Density")
    ax.set_xlabel("Swarm Size N (UAV Routers)")
    ax.set_ylabel("Packet Delivery Ratio (%)")
    ax.set_xticks(ns)
    ax.set_ylim(10, 103)
    ax.legend(loc="center right", fontsize=6.9, frameon=True)

    fig.tight_layout()
    save_all(fig, "fig9_sensitivity_and_churn_analysis")


def plot_fig10_overhead_and_dataplane(r1: dict, c99: dict, pyb: dict) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15.0, 4.3))

    # Panel (a): Header Overhead (%) vs Payload Size for 5-hop route
    ax = axes[0]
    rows_5hop = [r for r in r1["analytical_header_overhead_matrix"] if r["hops"] == 5]
    plds = [r["payload_bytes"] for r in rows_5hop]
    curves = [
        ("srh_prealloc_full16_pct", "Static Pre-Alloc 128b (H=16)", ":", "v", PALETTE["AODV"]),
        ("srh_prealloc_adapt128_pct", "Adaptive-H Pre-Alloc 128b", "-.", "^", PALETTE["AODV-LR"]),
        ("srh_compacted_128_pct", "Compacted Active 128b", "-", "o", PALETTE["INC-SRv6"]),
        ("srh_rfc9800_csid_adapt_pct", "RFC 9800 C-SID Adaptive-H", "-", "s", PALETTE["INC-SRv6-uSID"]),
    ]
    for field, lbl, ls, mk, col in curves:
        ax.plot(plds, [r[field] for r in rows_5hop], linestyle=ls, marker=mk, color=col,
                linewidth=2.0 if "C-SID" in lbl or "Compacted" in lbl else 1.5, label=lbl)
    ax.set_xscale("log", base=2)
    ax.set_xticks(plds)
    ax.set_xticklabels([str(p) for p in plds])
    ax.set_title("(a) 5-Hop SRH Overhead vs. Payload Size")
    ax.set_xlabel("UDP Payload Size (Bytes)")
    ax.set_ylabel("SRH Header Overhead Over IPv6+UDP (%)")
    ax.legend(loc="upper right", fontsize=6.9, frameon=True)

    # Panel (b): Path Depth H_max Sweep & Adaptive-H (S10)
    ax = axes[1]
    hm = r1["aggregated"]["suite_d_hmax"]["S10_HighSpeed_Churn_20pct"]
    labels = ["H=6", "H=8", "H=12", "H=16", "Adaptive-H"]
    keys = ["Hmax_6", "Hmax_8", "Hmax_12", "Hmax_16", "AdaptiveH"]
    pdrs = [100.0 * hm[k]["pdr"]["mean"] for k in keys]
    pre_mb = [hm[k]["data_tx_prealloc128_bytes"]["mean"] / 1e6 for k in keys]
    x = np.arange(len(labels))
    bars = ax.bar(x - 0.17, pdrs, width=0.34, color=PALETTE["INC-SRv6"], edgecolor="black", linewidth=0.5, label="PDR (%)")
    ax.set_ylabel("Packet Delivery Ratio (%)", color=PALETTE["INC-SRv6"])
    ax.set_ylim(45, 105)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15)

    axb = ax.twinx()
    axb.spines["top"].set_visible(False)
    axb.grid(False)
    axb.bar(x + 0.17, pre_mb, width=0.34, color=PALETTE["INC-SRv6-uSID"], edgecolor="black", linewidth=0.5, alpha=0.85, label="Pre-Alloc DATA MB")
    axb.set_ylabel("Pre-Allocated 128b DATA Volume (MB)", color=PALETTE["INC-SRv6-uSID"])
    axb.set_ylim(0, 78)
    ax.set_title("(b) Path Depth Bound & Adaptive-H (S10)")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = axb.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=7.0, frameon=True)

    # Panel (c): Native Fixed-Point C99 vs Pure-Python Per-Packet CPU Latency
    ax = axes[2]
    ops = ["ACK\n(Stages 1+3)", "Forward\n(Stages 1–3)", "Failover\n(Stages 1–4)"]
    py_ns = [
        pyb["results"]["ack_suffix_and_pointer"]["median_ns_per_packet"],
        pyb["results"]["four_stage_forward"]["median_ns_per_packet"],
        pyb["results"]["four_stage_link_down"]["median_ns_per_packet"],
    ]
    c128_ns = [
        c99["results"]["ack_suffix_and_pointer_128b"]["median_ns_per_packet"],
        c99["results"]["four_stage_forward_128b"]["median_ns_per_packet"],
        c99["results"]["four_stage_link_down_128b"]["median_ns_per_packet"],
    ]
    xc = np.arange(len(ops))
    ax.bar(xc - 0.18, py_ns, width=0.35, color="#999999", edgecolor="black", linewidth=0.5, label="Python 3.10 DES Ref.")
    bars_c = ax.bar(xc + 0.18, c128_ns, width=0.35, color=PALETTE["INC-SRv6"], edgecolor="black", linewidth=0.5, label="Compiled C99 Q16.16")
    ax.set_yscale("log")
    ax.set_xticks(xc)
    ax.set_xticklabels(ops)
    ax.set_ylim(50, 120000)
    ax.set_ylabel("Median Per-Packet CPU Time (ns, Log Scale)")
    ax.set_title("(c) Native C99/eBPF Kernel vs. Python Timing")
    for b, v in zip(bars_c, c128_ns):
        ax.text(b.get_x() + b.get_width() / 2.0, v * 1.25, f"{v:.0f} ns", ha="center", va="bottom", fontsize=7.8, fontweight="bold")
    ax.legend(loc="upper left", fontsize=7.2, frameon=True)

    fig.tight_layout()
    save_all(fig, "fig10_header_overhead_and_dataplane")


def main() -> None:
    base = json.loads(BASE_SUMMARY.read_text())
    r1 = json.loads(R1_L3_SUMMARY.read_text())
    ns3 = json.loads(NS3_SUMMARY.read_text())
    c99 = json.loads(C99_BENCH.read_text())
    pyb = json.loads(PY_BENCH.read_text())

    plot_fig7_ns3_wireless(ns3)
    plot_fig8_upper_bound_and_sweeps(base, r1)
    plot_fig9_sensitivity(r1)
    plot_fig10_overhead_and_dataplane(r1, c99, pyb)
    print("Generated fig7..fig10 PDF/PNG/SVG successfully.")


if __name__ == "__main__":
    main()
