#!/usr/bin/env python3
"""Parallel ns-3.47 wireless MAC/PHY + Nakagami-m fading campaign runner (WP1).

Exports exact 3D UAV waypoint trajectories, flow schedules, and physical relay
outages, executes `ns3_wireless/inc_srv6_wireless_sim` across paired seeds, and
aggregates means, 95% CIs, paired differences, PHY air-time, and MAC/PHY drops.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import math
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inc_srv6_r1 import TopologyScaled


def mean_ci(values):
    vals = [v for v in values if v is not None and v >= 0]
    if not vals:
        return {"mean": None, "ci95_halfwidth": None, "n": 0}
    crit = 2.262 if len(vals) == 10 else (2.776 if len(vals) == 5 else 1.96)
    hw = crit * statistics.stdev(vals) / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
    return {"mean": statistics.mean(vals), "ci95_halfwidth": hw, "n": len(vals)}


def export_trajectory_from_topology(top, out_path: Path, payload_bytes=512, pkt_interval=0.40):
    lines = [f"HEADER {top.n} {36.0:.3f} {42.0:.3f} {payload_bytes} {pkt_interval:.4f}"]
    for u in range(top.n):
        legs = top.legs[u]
        if not legs:
            continue
        # Initial waypoint at t=0
        t0, _, p0, _ = legs[0]
        lines.append(f"WP {u} {t0:.6f} {p0[0]:.3f} {p0[1]:.3f} {p0[2]:.3f}")
        for a, b, p, vel in legs:
            dt = b - a
            end_p = (p[0] + vel[0] * dt, p[1] + vel[1] * dt, p[2] + vel[2] * dt)
            lines.append(f"WP {u} {b:.6f} {end_p[0]:.3f} {end_p[1]:.3f} {end_p[2]:.3f}")
    for s, d, st in top.flows:
        lines.append(f"FLOW {s} {d} {st:.6f}")
    for t, up, u in sorted(top.failures, key=lambda x: x[0]):
        lines.append(f"FAIL {t:.6f} {1 if up else 0} {u}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n")


def export_fanet_calibration_traj(seed: int, speed_mps: float, out_path: Path,
                                  n_nodes=30, box_xy=620.0, box_z=220.0,
                                  duration=36.0, horizon=42.0, num_flows=6):
    """Canonical 30-node 3D FANET RWP speed-scaling benchmark for R1-2 curve reproduction."""
    rng = random.Random(seed + int(speed_mps * 100))
    lines = [f"HEADER {n_nodes} {duration:.3f} {horizon:.3f} 512 0.4000"]
    lo, hi = max(2.0, 0.8 * speed_mps), 1.2 * speed_mps
    for u in range(n_nodes):
        t = 0.0
        p = [rng.uniform(0, box_xy), rng.uniform(0, box_xy), rng.uniform(0, box_z)]
        lines.append(f"WP {u} 0.000000 {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}")
        while t < horizon - 1e-6:
            tgt = [rng.uniform(0, box_xy), rng.uniform(0, box_xy), rng.uniform(0, box_z)]
            dist = math.dist(p, tgt)
            spd = rng.uniform(lo, hi)
            dt = min(dist / spd, horizon - t)
            if dt < 1e-5:
                continue
            vel = [(tgt[k] - p[k]) * spd / dist for k in range(3)]
            p = [p[k] + vel[k] * dt for k in range(3)]
            t += dt
            lines.append(f"WP {u} {t:.6f} {p[0]:.3f} {p[1]:.3f} {p[2]:.3f}")
    tr_rng = random.Random(seed + 55555)
    for _ in range(num_flows):
        s, d = tr_rng.sample(range(n_nodes), 2)
        lines.append(f"FLOW {s} {d} {tr_rng.uniform(2.0, 4.0):.6f}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n")


def run_one_ns3(binary: str, traj_path: str, scenario: str, protocol: str, seed: int, out_json: str, resume: bool):
    out_p = Path(out_json)
    if resume and out_p.exists():
        try:
            return json.loads(out_p.read_text())
        except Exception:
            pass
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = out_p.with_suffix(".tmp.json")
    t0 = time.monotonic()
    cmd = [
        binary,
        f"--trajFile={traj_path}",
        f"--scenario={scenario}",
        f"--protocol={protocol}",
        f"--seed={seed}",
        f"--outJson={tmp_p}",
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    data = json.loads(tmp_p.read_text())
    data["wall_seconds"] = time.monotonic() - t0
    tmp_p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp_p.replace(out_p)
    return data


def aggregate_group(runs):
    fields = (
        "pdr",
        "mean_delay_ms",
        "p95_delay_ms",
        "phy_tx_data_frames",
        "phy_tx_data_bytes",
        "phy_tx_ctrl_frames",
        "phy_tx_ctrl_bytes",
        "phy_airtime_s",
        "phy_rx_drops",
        "mac_retry_exhaust_drops",
        "inc_fast_failovers",
    )
    res = {f: mean_ci([r[f] for r in runs]) for f in fields}
    recs = [r["recovery_mean_s"] for r in runs if r.get("recovery_events", 0) > 0 and r.get("recovery_mean_s", -1) >= 0]
    res["recovery_s_observed"] = mean_ci(recs)
    res["recovery_censored_total"] = sum(r.get("recovery_censored", 0) for r in runs)
    res["recovery_events_total"] = sum(r.get("recovery_events", 0) for r in runs)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=44)
    ap.add_argument("--nodes", type=int, default=30, help="Wireless swarm size (constant density)")
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(1001, 1006)))
    ap.add_argument("--output", default=str(ROOT / "results/issue-1/ns3_wireless"))
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    binary = str(ROOT / "ns3_wireless/inc_srv6_wireless_sim")
    out_dir = Path(args.output)
    traj_dir = out_dir / "trajectories"
    runs_dir = out_dir / "runs"

    main_scenarios = ["S1_Cruise_15mps", "S3_HighSpeed_35mps", "S10_HighSpeed_Churn_20pct"]
    main_protocols = [
        "INC-SRv6",
        "INC-SRv6-uSID",
        "INC-SRv6-LQ",
        "INC-SRv6-BFD150",
        "INC-SRv6-BFD300",
        "AODV",
        "AODV-LR",
        "DSR",
        "OLSR",
        "OLSR-Fast",
        "80211s",
    ]

    jobs = []
    # 1. Export trajectories & build jobs for main wireless scenarios (S1, S3, S10 x 10 seeds)
    for sc in main_scenarios:
        for seed in args.seeds:
            tpath = traj_dir / f"{sc}_N{args.nodes}_seed{seed}.txt"
            if not tpath.exists():
                nflows = max(6, round(40 * args.nodes / 200))
                top = TopologyScaled(seed, sc, n=args.nodes, scale_mode="constant_density", num_flows=nflows)
                export_trajectory_from_topology(top, tpath)
            for proto in main_protocols:
                ojson = runs_dir / sc / f"seed{seed}_{proto}.json"
                jobs.append((binary, str(tpath), sc, proto, seed, str(ojson), args.resume))

    # 2. Canonical 30-node FANET speed-sweep calibration curve (R1-2: 5..45 m/s x 5 seeds)
    calib_speeds = [5, 15, 25, 35, 45]
    calib_protos = ["INC-SRv6", "INC-SRv6-uSID", "AODV", "AODV-LR", "DSR", "OLSR", "80211s"]
    calib_seeds = args.seeds[:5]
    for spd in calib_speeds:
        sc_lbl = f"FANET36_{spd}mps"
        for seed in calib_seeds:
            tpath = traj_dir / f"{sc_lbl}_seed{seed}.txt"
            if not tpath.exists():
                export_fanet_calibration_traj(seed, float(spd), tpath, n_nodes=args.nodes)
            for proto in calib_protos:
                ojson = runs_dir / sc_lbl / f"seed{seed}_{proto}.json"
                jobs.append((binary, str(tpath), sc_lbl, proto, seed, str(ojson), args.resume))

    # 3. S10 Wireless Offered-Load Sweep (5, 10, 20 pkts/s/flow alongside baseline 2.5 pkts/s)
    load_rates_pps = [5, 10, 20]
    load_protos = ["INC-SRv6", "INC-SRv6-uSID", "AODV", "AODV-LR", "DSR", "OLSR-Fast", "80211s"]
    nflows_load = max(6, round(40 * args.nodes / 200))
    for pps in load_rates_pps:
        sc_lbl = f"S10_Load_{pps}pps"
        pkt_int = 1.0 / float(pps)
        for seed in args.seeds:
            tpath = traj_dir / f"{sc_lbl}_N{args.nodes}_seed{seed}.txt"
            if not tpath.exists():
                top = TopologyScaled(
                    seed,
                    "S10_HighSpeed_Churn_20pct",
                    n=args.nodes,
                    scale_mode="constant_density",
                    num_flows=nflows_load,
                )
                export_trajectory_from_topology(top, tpath, payload_bytes=512, pkt_interval=pkt_int)
            for proto in load_protos:
                ojson = runs_dir / sc_lbl / f"seed{seed}_{proto}.json"
                jobs.append((binary, str(tpath), sc_lbl, proto, seed, str(ojson), args.resume))

    # Sort Longest-Processing-Time-First (80211s first, then INC-SRv6*, then others) to prevent tail stragglers
    def job_priority(jb):
        pr = jb[3]
        if pr == "80211s":
            return 0
        if pr.startswith("INC-SRv6"):
            return 1
        if pr == "AODV-LR":
            return 2
        return 3

    jobs.sort(key=job_priority)

    print(f"Launching {len(jobs)} ns-3.47 wireless runs across {args.workers} workers...", flush=True)
    t0 = time.monotonic()
    all_results = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(run_one_ns3, *jb) for jb in jobs]
        for i, fut in enumerate(as_completed(futs), 1):
            all_results.append(fut.result())
            if i % 30 == 0 or i == len(jobs):
                print(f"  [{i}/{len(jobs)}] ns-3 wireless runs finished ({time.monotonic()-t0:.1f}s)", flush=True)

    by_sc_proto = {}
    for r in all_results:
        by_sc_proto.setdefault(r["scenario"], {}).setdefault(r["protocol"], []).append(r)

    summary_scenarios = {}
    paired_vs_inc = {}
    for sc, pmap in sorted(by_sc_proto.items()):
        summary_scenarios[sc] = {
            proto: aggregate_group(sorted(rlist, key=lambda x: x["seed"]))
            for proto, rlist in sorted(pmap.items())
        }
        if "INC-SRv6" in pmap:
            inc_seed = {r["seed"]: r for r in pmap["INC-SRv6"]}
            paired_vs_inc[sc] = {}
            for proto, rlist in sorted(pmap.items()):
                if proto == "INC-SRv6":
                    continue
                oth = {r["seed"]: r for r in rlist}
                common = sorted(inc_seed.keys() & oth.keys())
                paired_vs_inc[sc][proto] = {
                    m: mean_ci([inc_seed[s][m] - oth[s][m] for s in common])
                    for m in ("pdr", "mean_delay_ms", "p95_delay_ms", "phy_tx_ctrl_frames", "phy_airtime_s")
                }

    summary = {
        "schema_version": 1,
        "issue": 1,
        "simulator": "ns-3.47 (YansWifiPhy + 802.11a CSMA/CA + LogDistance + Nakagami-m fading)",
        "host": platform.node(),
        "num_nodes_main": args.nodes,
        "seeds_main": args.seeds,
        "total_runs": len(all_results),
        "wall_seconds": time.monotonic() - t0,
        "scenarios": summary_scenarios,
        "paired_inc_minus_comparator": paired_vs_inc,
    }
    sum_path = out_dir / "ns3_wireless_summary.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Wrote {sum_path} ({len(all_results)} wireless runs in {summary['wall_seconds']:.1f}s).", flush=True)


if __name__ == "__main__":
    main()
