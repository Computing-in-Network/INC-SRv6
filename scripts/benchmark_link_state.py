#!/usr/bin/env python3
"""Isolated full-horizon link-state timing, separate from campaign contention."""
import json
import os
from pathlib import Path
import platform
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from inc_srv6 import Simulation, Topology
from run_campaign import fingerprint


def main():
    topology = Topology(1001,'S1_Cruise_15mps')
    rows = []
    for protocol in ('OSPF-SRv6','OLSR-L3'):
        started = time.perf_counter()
        result = Simulation(topology,protocol).run()
        elapsed = time.perf_counter()-started
        rows.append({'protocol':protocol,'wall_seconds':elapsed,'under_1_5s':elapsed<1.5,
                     'pdr':result['pdr'],'control_packets':result['control_packets'],
                     'spf_tree_builds':result['stats'].get('spf_tree_builds',0)})
    output = {'source_sha256':fingerprint(),'host':platform.node(),
              'python':platform.python_version(),'logical_cpus':os.cpu_count(),
              'scenario':topology.scenario,'seed':topology.seed,'simulated_horizon_s':50,
              'scope':'Full Simulation.run, excluding topology precomputation; sequential protocols after campaign workers exit.',
              'results':rows,'under_1_5s_target_met':all(row['under_1_5s'] for row in rows)}
    path = Path('results/runtime_diagnostic.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(output,indent=2)+'\n')
    print(json.dumps(output,indent=2))


if __name__=='__main__':main()
