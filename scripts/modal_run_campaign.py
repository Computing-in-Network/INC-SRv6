#!/usr/bin/env python3
"""Run INC-SRv6 verification, microbenchmark, and simulation campaign on Modal serverless CPUs."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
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


@app.function(cpu=20.0, timeout=3600)
def run_inc_srv6_modal(
    mode: str = "smoke",
    workers: int = 20,
    scenarios: str = "S1_Cruise_15mps",
    seeds: str = "1001",
    protocols: str = "INC-SRv6,INC-SRv6-uSID",
) -> bytes:
    """Execute unit tests, SRH microbenchmark, and requested simulation inside a Modal container."""
    env = os.environ.copy()
    env["PYTHONPATH"] = "/workspace/src"

    out_dir = Path("/tmp/modal_results") / mode
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Run 64 deterministic unit tests
    ut_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "/workspace/tests", "-p", "test_*.py", "-v"],
        cwd="/workspace",
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    (out_dir / "unit_tests.txt").write_text(ut_proc.stdout + ut_proc.stderr, encoding="utf-8")

    # 2. Run SRH 4-stage pipeline CPU microbenchmark on Modal CPU
    subprocess.run(
        [
            sys.executable,
            "/workspace/scripts/benchmark_srh_pipeline.py",
            "--output",
            str(out_dir / "microbenchmark.json"),
        ],
        cwd="/workspace",
        env=env,
        check=True,
    )

    # 3. Run simulation campaign on Modal
    cmd = [
        sys.executable,
        "/workspace/scripts/run_campaign.py",
        "--workers",
        str(workers),
        "--output",
        str(out_dir),
    ]
    if scenarios:
        cmd += ["--scenarios"] + [s.strip() for s in scenarios.split(",") if s.strip()]
    if seeds:
        cmd += ["--seeds"] + [s.strip() for s in seeds.split(",") if s.strip()]
    if protocols:
        cmd += ["--protocols"] + [p.strip() for p in protocols.split(",") if p.strip()]

    subprocess.run(cmd, cwd="/workspace", env=env, check=True)

    # Package results into a tar.gz archive and return bytes
    tar_path = Path("/tmp/modal_output.tar.gz")
    with tarfile.open(tar_path, "w:gz") as tar:
        tar.add(out_dir, arcname=mode)
    return tar_path.read_bytes()


@app.local_entrypoint()
def main(
    mode: str = "smoke",
    workers: int = 20,
    scenarios: str = "S1_Cruise_15mps",
    seeds: str = "1001",
    protocols: str = "INC-SRv6,INC-SRv6-uSID",
    run_id: str = "",
):
    git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    git_short = git_commit[:8]
    git_branch = subprocess.check_output(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=ROOT, text=True).strip()
    if not run_id:
        ts_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = f"{ts_str}-modal-{mode}-{git_short}"

    print(f"=== Launching INC-SRv6 on Modal (workspace=zyren-compin, cpu={workers}, run_id={run_id}) ===")
    archive_bytes = run_inc_srv6_modal.remote(
        mode=mode,
        workers=workers,
        scenarios=scenarios,
        seeds=seeds,
        protocols=protocols,
    )

    # Save archive and extracted results locally under results/modal_stage/<run_id>/
    stage_dir = ROOT / "results" / "modal_stage" / run_id
    stage_dir.mkdir(parents=True, exist_ok=True)
    archive_name = f"{run_id}.tar.gz"
    archive_path = stage_dir / archive_name
    archive_path.write_bytes(archive_bytes)

    sha256_hex = hashlib.sha256(archive_bytes).hexdigest()
    size_bytes = len(archive_bytes)
    cos_prefix = f"users/rzy/simulation-results/INC-SRv6/{run_id}"

    sim_cmd = (
        f"modal run scripts/modal_run_campaign.py --mode {mode} --workers {workers} "
        f"--scenarios {scenarios} --seeds {seeds} --protocols {protocols}"
    )

    manifest = {
        "schema_version": "1.0",
        "project": "INC-SRv6",
        "run_id": run_id,
        "created_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": "modal",
        "user": "rzy",
        "slots": f"modal-cpu-{workers}",
        "ts_slots": workers,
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
    print("=== Modal simulation complete! Generated manifest.json ===")
    print(manifest_path.read_text(encoding="utf-8"))
