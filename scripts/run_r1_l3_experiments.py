#!/usr/bin/env python3
"""Parallel runner for all Round-1 L3 experiments (WP2, WP3, WP4, WP6).

Uses fine-grained per-task scheduling across 46 CPU workers with per-worker
topology caching and atomic checkpoint resume under results/issue-1/l3_r1/.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from inc_srv6.topology import SCENARIOS, Topology
from inc_srv6_r1 import (
    SimulationR1,
    TopologyScaled,
    compute_header_overhead_table,
)

_WORKER_TOP_CACHE = {}


def get_worker_topology(sc, seed, n_nodes, scale_mode):
    key = (sc, seed, n_nodes, scale_mode)
    top = _WORKER_TOP_CACHE.get(key)
    if top is None:
        if len(_WORKER_TOP_CACHE) >= 3:
            _WORKER_TOP_CACHE.clear()
        if n_nodes == 200 and scale_mode == "default":
            top = Topology(seed, sc)
        else:
            top = TopologyScaled(seed, sc, n=n_nodes, scale_mode=scale_mode)
        _WORKER_TOP_CACHE[key] = top
    return top


def mean_ci(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return {"mean": None, "ci95_halfwidth": None, "n": 0}
    crit = 2.262 if len(vals) == 10 else (2.776 if len(vals) == 5 else 1.96)
    hw = crit * statistics.stdev(vals) / math.sqrt(len(vals)) if len(vals) > 1 else 0.0
    return {"mean": statistics.mean(vals), "ci95_halfwidth": hw, "n": len(vals)}


def summarize_runs(runs):
    metrics = (
        "pdr",
        "mean_delay_ms",
        "p95_delay_ms",
        "control_packets",
        "control_bytes",
        "data_tx_packets",
        "data_tx_bytes",
    )
    out = {m: mean_ci([r[m] for r in runs]) for m in metrics}
    out["route_oscillations"] = mean_ci([r["stats"].get("route_oscillations", 0) for r in runs])
    out["data_stale_misselections"] = mean_ci([r["stats"].get("data_stale_misselections", 0) for r in runs])
    out["fast_failovers"] = mean_ci([r["stats"].get("fast_failovers", 0) for r in runs])
    out["local_salvages"] = mean_ci([r["stats"].get("local_salvages", 0) for r in runs])
    out["local_repairs_initiated"] = mean_ci([r["stats"].get("local_repairs_initiated", 0) for r in runs])
    out["born_connected_ratio"] = mean_ci([
        r["stats"].get("born_topologically_connected", r["generated"]) / max(1, r["generated"])
        for r in runs
    ])
    out["data_tx_prealloc128_bytes"] = mean_ci([
        r["stats"].get("data_tx_prealloc128_bytes", r["data_tx_bytes"]) for r in runs
    ])
    out["data_tx_csid_rfc9800_bytes"] = mean_ci([
        r["stats"].get("data_tx_csid_rfc9800_bytes", r["data_tx_bytes"]) for r in runs
    ])
    rec = [f["recovery_s"] for r in runs for f in r.get("fault_recovery", [])]
    out["recovery_s_observed"] = mean_ci(rec)
    out["recovery_censored"] = sum(v is None for v in rec)
    out["recovery_fault_events"] = len(rec)
    return out


def build_task_list(seeds):
    tasks = []
    sweep_seeds = seeds[:5] if len(seeds) >= 5 else seeds

    # 1. Suite A: New main comparators across all 10 scenarios x all 10 seeds
    suite_a_protos = [
        ("Oracle-LocalReroute", "Oracle-LocalReroute", {}, 512, "compacted"),
        ("AODV-LocalRepair", "AODV-LocalRepair", {}, 512, "compacted"),
        ("Q-FANET", "Q-FANET", {}, 512, "compacted"),
        ("INC-SRv6-LQ", "INC-SRv6-LQ", {"lq_mode": True}, 512, "compacted"),
        ("INC-SRv6-AdaptiveH", "INC-SRv6-AdaptiveH", {"adaptive_h": True}, 512, "compacted"),
        ("INC-SRv6-Diag", "INC-SRv6", {}, 512, "compacted"),
    ]
    for sc in SCENARIOS:
        for seed in seeds:
            for label, proto, cfg, pld, wmode in suite_a_protos:
                tasks.append(("suite_a", sc, seed, 200, "default", label, proto, cfg, pld, wmode))

    # 2. Suite B: 5-Baseline hyperparameter sweeps on S3 and S10
    sweep_scenarios = ("S3_HighSpeed_35mps", "S10_HighSpeed_Churn_20pct")
    baseline_sweeps = [
        ("OLSR_fast025", "OLSR-L3", {"hello_interval": 0.25, "lsa_interval": 0.5, "spf_cache_s": 0.25}),
        ("OLSR_med050", "OLSR-L3", {"hello_interval": 0.50, "lsa_interval": 1.0, "spf_cache_s": 0.50}),
        ("OLSR_def100", "OLSR-L3", {"hello_interval": 1.00, "lsa_interval": 2.0, "spf_cache_s": 1.00}),
        ("OLSR_slow200", "OLSR-L3", {"hello_interval": 2.00, "lsa_interval": 4.0, "spf_cache_s": 1.00}),
        ("OSPF_fast025", "OSPF-SRv6", {"hello_interval": 0.25, "lsa_interval": 0.5, "spf_cache_s": 0.25}),
        ("OSPF_med050", "OSPF-SRv6", {"hello_interval": 0.50, "lsa_interval": 1.0, "spf_cache_s": 0.50}),
        ("OSPF_def100", "OSPF-SRv6", {"hello_interval": 1.00, "lsa_interval": 2.0, "spf_cache_s": 1.00}),
        ("OSPF_slow200", "OSPF-SRv6", {"hello_interval": 2.00, "lsa_interval": 4.0, "spf_cache_s": 1.00}),
        ("AODV_cd005", "AODV-L3", {"rreq_cooldown": 0.05, "route_expiry": 3.0, "hello_interval": 0.5}),
        ("AODV_cd015", "AODV-L3", {"rreq_cooldown": 0.15, "route_expiry": 5.0, "hello_interval": 0.5}),
        ("AODV_def050", "AODV-L3", {"rreq_cooldown": 0.50, "route_expiry": 8.0, "hello_interval": 1.0}),
        ("AODV_cd100", "AODV-L3", {"rreq_cooldown": 1.00, "route_expiry": 12.0, "hello_interval": 1.0}),
        ("QRouting_def", "Q-Routing-L3", {"eta": 0.3, "eps": 0.10, "q_init": 0.01, "beacon_q": False}),
        ("QRouting_pess", "Q-Routing-L3", {"eta": 0.6, "eps": 0.05, "q_init": 0.08, "beacon_q": False}),
        ("QRouting_bcn06", "Q-Routing-L3", {"eta": 0.6, "eps": 0.05, "q_init": 0.08, "beacon_q": True, "hello_interval": 0.5}),
        ("QRouting_bcn08", "Q-Routing-L3", {"eta": 0.8, "eps": 0.02, "q_init": 0.08, "beacon_q": True, "hello_interval": 0.5}),
        ("Ant_fast05", "AntHocNet-L3", {"proactive_interval": 0.5, "evap": 0.85, "rreq_cooldown": 0.15}),
        ("Ant_med10", "AntHocNet-L3", {"proactive_interval": 1.0, "evap": 0.90, "rreq_cooldown": 0.25}),
        ("Ant_def20", "AntHocNet-L3", {"proactive_interval": 2.0, "evap": 0.90, "rreq_cooldown": 0.50}),
        ("Ant_slow40", "AntHocNet-L3", {"proactive_interval": 4.0, "evap": 0.95, "rreq_cooldown": 0.50}),
        ("QFANET_slow100", "Q-FANET", {"hello_interval": 2.00, "window_k": 5, "alpha": 0.50}),
        ("QFANET_def050", "Q-FANET", {"hello_interval": 1.00, "window_k": 5, "alpha": 0.60}),
        ("QFANET_fast025", "Q-FANET", {"hello_interval": 0.50, "window_k": 5, "alpha": 0.60}),
        ("QFANET_aggr025", "Q-FANET", {"hello_interval": 0.25, "window_k": 3, "alpha": 0.80}),
    ]
    for sc in sweep_scenarios:
        for seed in sweep_seeds:
            for label, proto, cfg in baseline_sweeps:
                tasks.append(("suite_b_baselines", sc, seed, 200, "default", label, proto, cfg, 512, "compacted"))

    # 3. Suite C1 & C2: Sensitivity sweeps on theta and tau (S3 and S10)
    for sc in sweep_scenarios:
        for seed in sweep_seeds:
            for th in (0.35, 0.45, 0.51, 0.60, 0.70):
                tasks.append((
                    "suite_c_theta_calibrated", sc, seed, 200, "default",
                    f"theta_{th:.2f}_cal", "INC-SRv6",
                    {"theta": th, "theta_floor": th + 0.01, "alpha0": max(0.85, th + 0.15)},
                    512, "compacted",
                ))
                tasks.append((
                    "suite_c_theta_fixed_alpha", sc, seed, 200, "default",
                    f"theta_{th:.2f}_fixed", "INC-SRv6",
                    {"theta": th, "theta_floor": 0.52, "alpha0": 0.85},
                    512, "compacted",
                ))
            for tau in (1.0, 2.0, 4.0, 8.0, 16.0, 32.0):
                tasks.append((
                    "suite_c_tau", sc, seed, 200, "default",
                    f"tau_{tau:g}s", "INC-SRv6",
                    {"tau": tau},
                    512, "compacted",
                ))

    # 4. Suite C3: Swarm size N in {50, 100, 200, 300} (constant density) on S3 and S10
    scale_protos = [
        ("INC-SRv6", "INC-SRv6", {}),
        ("INC-SRv6-uSID", "INC-SRv6-uSID", {}),
        ("AODV-L3", "AODV-L3", {}),
        ("AODV-LocalRepair", "AODV-LocalRepair", {}),
        ("OLSR-L3", "OLSR-L3", {}),
        ("Oracle-LocalReroute", "Oracle-LocalReroute", {}),
    ]
    for sc in sweep_scenarios:
        for n_nodes in (50, 100, 200, 300):
            for seed in sweep_seeds:
                for label, proto, cfg in scale_protos:
                    tasks.append((
                        "suite_c_swarm_n", sc, seed, n_nodes, "constant_density",
                        f"N{n_nodes}_{label}", proto, cfg, 512, "compacted",
                    ))

    # 5. Suite D: Max path depth H_max & Payload size sweeps
    for sc in sweep_scenarios:
        for seed in sweep_seeds:
            for hmax in (6, 8, 12, 16):
                tasks.append((
                    "suite_d_hmax", sc, seed, 200, "default",
                    f"Hmax_{hmax}", "INC-SRv6", {"max_hops": hmax}, 512, "compacted",
                ))
            tasks.append((
                "suite_d_hmax", sc, seed, 200, "default",
                "AdaptiveH", "INC-SRv6-AdaptiveH", {"adaptive_h": True}, 512, "compacted",
            ))

    for pld in (64, 128, 256, 512, 1024, 1400):
        for seed in sweep_seeds:
            tasks.append(("suite_d_payload", "S10_HighSpeed_Churn_20pct", seed, 200, "default", f"pld_{pld}_INC128", "INC-SRv6", {}, pld, "compacted"))
            tasks.append(("suite_d_payload", "S10_HighSpeed_Churn_20pct", seed, 200, "default", f"pld_{pld}_AdaptPre128", "INC-SRv6-AdaptiveH", {"adaptive_h": True}, pld, "prealloc_128"))
            tasks.append(("suite_d_payload", "S10_HighSpeed_Churn_20pct", seed, 200, "default", f"pld_{pld}_CSID_RFC9800", "INC-SRv6-AdaptiveH", {"adaptive_h": True}, pld, "csid_rfc9800"))
            tasks.append(("suite_d_payload", "S10_HighSpeed_Churn_20pct", seed, 200, "default", f"pld_{pld}_AODV_LR", "AODV-LocalRepair", {}, pld, "compacted"))

    return tasks


def execute_single(task, ckpt_dir, resume):
    suite, sc, seed, n_nodes, scale_mode, label, proto, cfg, pld, wmode = task
    safe_key = f"{suite}__{sc}__{seed}__N{n_nodes}__{label}.json"
    cpath = ckpt_dir / safe_key
    if resume and cpath.exists():
        try:
            return json.loads(cpath.read_text())
        except Exception:
            pass

    top = get_worker_topology(sc, seed, n_nodes, scale_mode)
    t0 = time.monotonic()
    res = SimulationR1(top, proto, payload_bytes=pld, wire_mode=wmode, cfg=cfg).run()
    res["suite"] = suite
    res["label"] = label
    res["n_nodes"] = n_nodes
    res["scale_mode"] = scale_mode
    res["payload_bytes"] = pld
    res["wire_mode"] = wmode
    res["wall_seconds"] = time.monotonic() - t0
    res.pop("delivery_cohorts", None)

    tmp = cpath.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, sort_keys=True) + "\n")
    tmp.replace(cpath)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=min(46, os.cpu_count() or 1))
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(1001, 1011)))
    ap.add_argument("--output", default=str(ROOT / "results/issue-1/l3_r1"))
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.output)
    ckpt_dir = out_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    tasks = build_task_list(args.seeds)
    # Sort so adjacent tasks share (sc, seed, n_nodes, scale_mode) in worker cache
    tasks.sort(key=lambda t: (t[1], t[2], t[3], t[4], t[0], t[5]))

    print(f"Running {len(tasks)} L3 R1 simulations across {args.workers} workers...", flush=True)
    started = time.monotonic()
    all_runs = []

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futs = [pool.submit(execute_single, t, ckpt_dir, args.resume) for t in tasks]
        for idx, fut in enumerate(as_completed(futs), 1):
            all_runs.append(fut.result())
            if idx % 100 == 0 or idx == len(tasks):
                print(f"  [{idx}/{len(tasks)}] runs completed ({time.monotonic()-started:.1f}s elapsed)", flush=True)

    summary_by_suite = {}
    for r in all_runs:
        summary_by_suite.setdefault(r["suite"], {}).setdefault(r["scenario"], {}).setdefault(r["label"], []).append(r)

    aggregated = {}
    for suite, sc_map in sorted(summary_by_suite.items()):
        aggregated[suite] = {}
        for sc, lbl_map in sorted(sc_map.items()):
            aggregated[suite][sc] = {
                lbl: summarize_runs(sorted(runs, key=lambda x: x["seed"]))
                for lbl, runs in sorted(lbl_map.items())
            }

    paired_suite_a = {}
    for sc in SCENARIOS:
        runs_sc = [r for r in all_runs if r["suite"] == "suite_a" and r["scenario"] == sc]
        inc_by_seed = {r["seed"]: r for r in runs_sc if r["label"] == "INC-SRv6-Diag"}
        paired_suite_a[sc] = {}
        for lbl in sorted({r["label"] for r in runs_sc}):
            if lbl == "INC-SRv6-Diag":
                continue
            other = {r["seed"]: r for r in runs_sc if r["label"] == lbl}
            common = sorted(inc_by_seed.keys() & other.keys())
            paired_suite_a[sc][lbl] = {
                m: mean_ci([inc_by_seed[s][m] - other[s][m] for s in common if inc_by_seed[s][m] is not None and other[s][m] is not None])
                for m in ("pdr", "mean_delay_ms", "p95_delay_ms", "control_packets", "control_bytes")
            }

    overhead_matrix = compute_header_overhead_table()

    src_hash = hashlib.sha256()
    for p in sorted((ROOT / "src/inc_srv6_r1").glob("*.py")) + [Path(__file__).resolve()]:
        src_hash.update(p.name.encode())
        src_hash.update(p.read_bytes())

    final = {
        "schema_version": 1,
        "issue": 1,
        "manuscript_id": "electronics-4731716",
        "host": platform.node(),
        "python": platform.python_version(),
        "workers": args.workers,
        "seeds": args.seeds,
        "total_runs": len(all_runs),
        "wall_seconds": time.monotonic() - started,
        "r1_source_sha256": src_hash.hexdigest(),
        "aggregated": aggregated,
        "paired_inc_minus_comparator_suite_a": paired_suite_a,
        "analytical_header_overhead_matrix": overhead_matrix,
    }

    summary_path = out_dir / "r1_l3_summary.json"
    summary_path.write_text(json.dumps(final, indent=2) + "\n")
    raw_path = out_dir / "r1_l3_runs.json"
    raw_path.write_text(json.dumps(all_runs, indent=2) + "\n")
    print(f"Saved {summary_path} ({len(all_runs)} runs in {final['wall_seconds']:.1f}s).", flush=True)


if __name__ == "__main__":
    main()
