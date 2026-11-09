#!/usr/bin/env python3
"""Cost-optimized INC-SRv6 verification, microbenchmark, and simulation campaign on Modal serverless CPUs.

Cost-Governance Invariants:
1. Primary compute backend is ALWAYS the free `node09` server (via 44-core Task Spooler `ts` pool).
   Only execute on Modal when explicitly requested by the user or when `node09` is unavailable.
2. When executing on Modal, NEVER over-allocate multi-core containers (`cpu=20.0`) for single-threaded
   `(scenario, seed)` workers. Every worker function uses strictly `cpu=1.0` (1 vCPU per container)
   and scales horizontally via `.starmap()` across `(scenario, seed)` pairs with zero idle core billing.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[1]

image = (
    modal.Image.debian_slim(python_version="3.11")
    .add_local_dir(str(ROOT / "src"), remote_path="/workspace/src")
    .add_local_dir(str(ROOT / "tests"), remote_path="/workspace/tests")
    .add_local_dir(str(ROOT / "scripts"), remote_path="/workspace/scripts")
)

app = modal.App("inc-srv6-simulation", image=image)


@app.function(cpu=1.0, timeout=600)
def run_unit_and_microbenchmark() -> dict[str, str]:
    """Run the 64 deterministic unit tests and 4-stage SRH pipeline microbenchmark on a single 1-vCPU container."""
    env = os.environ.copy()
    env["PYTHONPATH"] = "/workspace/src"

    out_dir = Path("/tmp/modal_bench")
    out_dir.mkdir(parents=True, exist_ok=True)

    ut_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "/workspace/tests", "-p", "test_*.py", "-v"],
        cwd="/workspace",
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    bench_path = out_dir / "microbenchmark.json"
    subprocess.run(
        [
            sys.executable,
            "/workspace/scripts/benchmark_srh_pipeline.py",
            "--output",
            str(bench_path),
        ],
        cwd="/workspace",
        env=env,
        check=True,
    )
    return {
        "unit_tests_txt": ut_proc.stdout + ut_proc.stderr,
        "microbenchmark_json": bench_path.read_text(encoding="utf-8"),
    }


@app.function(cpu=1.0, max_containers=44, timeout=3600)
def run_scenario_seed_worker(scenario: str, seed: int, protocols: list[str]) -> list[dict]:
    """Run all requested protocols for a single (scenario, seed) pair on a 1-vCPU container (100% CPU utilization)."""
    sys.path.insert(0, "/workspace/src")
    sys.path.insert(0, "/workspace/scripts")
    from inc_srv6 import Simulation, Topology
    from run_campaign import SCHEMA, fingerprint

    source_hash = fingerprint()
    top = Topology(seed, scenario)
    results: list[dict] = []
    for protocol in protocols:
        start = time.monotonic()
        res = Simulation(top, protocol).run()
        res.update(
            schema_version=SCHEMA,
            source_sha256=source_hash,
            wall_seconds=time.monotonic() - start,
        )
        results.append(res)
    return results


@app.local_entrypoint()
def main(
    mode: str = "smoke",
    workers: int = 20,
    scenarios: str = "S1_Cruise_15mps",
    seeds: str = "1001",
    protocols: str = "INC-SRv6,INC-SRv6-uSID",
    run_id: str = "",
):
    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(ROOT / "scripts"))
    from inc_srv6 import PROTOCOLS
    from inc_srv6.topology import SCENARIOS
    from run_campaign import SCHEMA, aggregate, atomic, fingerprint, report

    git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    git_short = git_commit[:8]
    git_branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT, text=True).strip()
    if not run_id:
        ts_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{ts_str}-modal-{mode}-{git_short}"

    scenario_list = [s.strip() for s in scenarios.split(",") if s.strip()] if scenarios else list(SCENARIOS)
    seed_list = [int(s.strip()) for s in seeds.split(",") if s.strip()] if seeds else list(range(1001, 1011))
    protocol_list = [p.strip() for p in protocols.split(",") if p.strip()] if protocols else list(PROTOCOLS)

    tasks = [(sc, sd, protocol_list) for sc in scenario_list for sd in seed_list]
    effective_containers = min(workers, len(tasks))

    print(
        f"=== Launching Cost-Optimized INC-SRv6 on Modal "
        f"(workspace=zyren-compin, cpu=1.0/container, tasks={len(tasks)}, "
        f"max_active_containers={effective_containers}, run_id={run_id}) ==="
    )

    started = time.monotonic()

    # Spawn 1-vCPU unit test + microbenchmark check in parallel with simulation workers
    bench_call = run_unit_and_microbenchmark.spawn()

    rows: list[dict] = []
    if len(tasks) == 1:
        sc, sd, plist = tasks[0]
        rows.extend(run_scenario_seed_worker.remote(sc, sd, plist))
    else:
        for batch in run_scenario_seed_worker.starmap(tasks):
            rows.extend(batch)

    bench_data = bench_call.get()
    wall_seconds = time.monotonic() - started

    # Assemble standard directory layout locally and package into <run_id>.tar.gz
    stage_dir = ROOT / "results" / "modal_stage" / run_id
    out_dir = stage_dir / mode
    out_dir.mkdir(parents=True, exist_ok=True)

    (out_dir / "unit_tests.txt").write_text(bench_data["unit_tests_txt"], encoding="utf-8")
    (out_dir / "microbenchmark.json").write_text(bench_data["microbenchmark_json"], encoding="utf-8")
    bench_meta = json.loads(bench_data["microbenchmark_json"])

    for r in rows:
        run_path = out_dir / "runs" / r["scenario"] / str(r["seed"]) / f"{r['protocol']}.json"
        atomic(run_path, r)

    source_hash = fingerprint()
    groups, paired = aggregate(rows)
    summary = {
        "schema_version": SCHEMA,
        "source_sha256": source_hash,
        "host": bench_meta.get("host", "modal-1vcpu"),
        "python": bench_meta.get("python", "3.11"),
        "workers": effective_containers,
        "seeds": seed_list,
        "protocols": protocol_list,
        "completed_runs": len(rows),
        "wall_seconds": wall_seconds,
        "scenarios": groups,
        "paired_proposed_minus_comparator": paired,
        "configuration": {
            "nodes": 200,
            "radius_m": 220,
            "duration_s": 40,
            "drain_s": 10,
            "flows": 40,
            "packets_per_second_per_flow": 8,
            "payload_bytes": 512,
            "link_bps": 10000000,
            "processing_us": 20,
            "max_queue_packets": 128,
        },
    }
    atomic(out_dir / "campaign_summary.json", summary)
    report(summary, out_dir)

    archive_name = f"{run_id}.tar.gz"
    archive_path = stage_dir / archive_name
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(out_dir, arcname=mode)

    archive_bytes = archive_path.read_bytes()
    sha256_hex = hashlib.sha256(archive_bytes).hexdigest()
    size_bytes = len(archive_bytes)
    cos_prefix = f"users/rzy/simulation-results/INC-SRv6/{run_id}"

    sim_cmd = (
        f"modal run scripts/modal_run_campaign.py --mode {mode} --workers {effective_containers} "
        f"--scenarios {scenarios} --seeds {seeds} --protocols {protocols}"
    )

    manifest = {
        "schema_version": "1.0",
        "project": "INC-SRv6",
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": "modal",
        "user": "rzy",
        "slots": f"modal-1vcpu-x{effective_containers}",
        "ts_slots": effective_containers,
        "command": sim_cmd,
        "git": {
            "repository": "unicorners-compin/INC-SRv6",
            "branch": git_branch,
            "commit_sha": git_commit,
        },
        "cos": {
            "bucket": "compin-team-docs-1326842184",
            "region": "ap-chengdu",
            "prefix": cos_prefix + "/",
        },
        "files": [
            {
                "relative_path": archive_name,
                "cos_key": f"{cos_prefix}/{archive_name}",
                "size_bytes": size_bytes,
                "sha256": sha256_hex,
            }
        ],
    }

    manifest_path = stage_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("=== Cost-optimized Modal simulation complete! Generated manifest.json ===")
    print(manifest_path.read_text(encoding="utf-8"))
