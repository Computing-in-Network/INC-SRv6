#!/usr/bin/env python3
"""Reproducible multiprocessing campaign, per-run checkpoints and paired analysis."""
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
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from inc_srv6 import PROTOCOLS, Simulation, Topology
from inc_srv6.topology import SCENARIOS

SCHEMA=1

def fingerprint():
    root=Path(__file__).resolve().parents[1]
    h=hashlib.sha256()
    for p in sorted((root/'src/inc_srv6').glob('*.py'))+[Path(__file__).resolve()]:
        h.update(p.name.encode());h.update(p.read_bytes())
    return h.hexdigest()

def atomic(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2,sort_keys=True)+'\n');tmp.replace(path)

def worker(scenario,seed,protocols,out,source_hash,resume):
    started=time.monotonic()
    top=Topology(seed,scenario)
    results=[]
    for protocol in protocols:
        path=Path(out)/'runs'/scenario/str(seed)/(protocol+'.json')
        if resume and path.exists():
            old=json.loads(path.read_text())
            if old.get('source_sha256')==source_hash:
                results.append(old);continue
        start=time.monotonic()
        result=Simulation(top,protocol).run()
        result.update(schema_version=SCHEMA,source_sha256=source_hash,wall_seconds=time.monotonic()-start)
        atomic(path,result);results.append(result)
    return results,time.monotonic()-started

def mean_ci(values):
    values=[v for v in values if v is not None]
    if not values:return {'mean':None,'ci95_halfwidth':None,'n':0}
    # Student t(9) for ten independent seeds; normal approximation otherwise.
    critical=2.262 if len(values)==10 else 1.96
    return {'mean':statistics.mean(values),'ci95_halfwidth':critical*statistics.stdev(values)/math.sqrt(len(values)) if len(values)>1 else None,'n':len(values)}

def aggregate(rows):
    metrics=('pdr','mean_delay_ms','p95_delay_ms','control_packets','control_bytes','data_tx_packets','data_tx_bytes','time_average_geometric_degree')
    groups={}
    for scenario in sorted({r['scenario'] for r in rows}):
        groups[scenario]={}
        for protocol in PROTOCOLS:
            runs=sorted([r for r in rows if r['scenario']==scenario and r['protocol']==protocol],key=lambda r:r['seed'])
            if not runs:continue
            group={m:mean_ci([r[m] for r in runs]) for m in metrics}
            recovery=[f['recovery_s'] for r in runs for f in r['fault_recovery']]
            group['recovery_s_observed']=mean_ci(recovery)
            group['recovery_censored']=sum(v is None for v in recovery)
            group['recovery_fault_events']=len(recovery)
            group['seeds']=[r['seed'] for r in runs]
            groups[scenario][protocol]=group
    paired={}
    for scenario in groups:
        proposed={r['seed']:r for r in rows if r['scenario']==scenario and r['protocol']=='INC-SRv6'}
        paired[scenario]={}
        for protocol in groups[scenario]:
            if protocol=='INC-SRv6':continue
            other={r['seed']:r for r in rows if r['scenario']==scenario and r['protocol']==protocol}
            matched=sorted(proposed.keys() & other.keys())
            paired[scenario][protocol]={m:mean_ci([proposed[s][m]-other[s][m] for s in matched if proposed[s][m] is not None and other[s][m] is not None]) for m in ('pdr','mean_delay_ms','control_bytes')}
    return groups,paired

def report(summary,out):
    groups=summary['scenarios'];lines=[
      '# INC-SRv6 pure-L3 engineering analysis','',
      '## Execution and reproducibility','',
      f"Host: `{summary['host']}`; Python {summary['python']}; workers: {summary['workers']}; source SHA-256: `{summary['source_sha256']}`.",
      f"Completed {summary['completed_runs']} protocol runs across {len(groups)} scenarios and seeds {summary['seeds']}. Campaign wall time: {summary['wall_seconds']:.1f} s.",
      '', 'The experiment models 200 UAVs in 1500 × 1500 × 300 m, 220 m contacts, exact quadratic contact boundaries on piecewise-linear waypoint legs, 40 s offered traffic and a 10 s drain. Forty fixed endpoint CBR flows emit 512-byte payloads at 8 packets/s, starting uniformly in [2,4] s. Each directed interface has a 10 Mbps FIFO with a capacity of 128 packets (including an in-service packet), 20 µs processing per transmission and geometric propagation. Both enqueue and dequeue check L3 reachability; an in-flight packet also needs an active contact at arrival. There is no MAC, radio interference, retransmission or transport feedback.',
      '', 'All protocols use identical geometry, failures, flow pairs and start times for a given seed. Routing has no access to future contacts or global connectivity. HELLO, LSA/TC and RREQ use one charged link-local multicast transmission per sender, delivered to all current connected L3 neighbors. Failure victims are selected only from non-endpoint relays; all flow endpoints remain up. PDR still includes disconnected flow pairs and is not conditional on instantaneous reachability.',
      '', '## Four-Stage SRv6 Packet & Pointer Processing Workflow','',
      '1. Stage 1: Ingress SRH Suffix Learning — normalized per-neighbor priors, lazy 8 s aging, per-generation/direction/target deduplication, hop-distance protection against longer detours, DATA suffix learning and full traversed suffix reinforcement. New priors preserve confident routes; active DATA forwarding refreshes freshness with a 250 ms activity window.',
      '2. Stage 2: Confidence-Gated Next-Hop Selection & Bounded Cloning — strict 0.51 gate, strict source buffering below confidence, best-effort relay forwarding, least-probed exploration with weight and seeded-random tie breaks, relay probes, 50 ms source and 250 ms relay destination cooldowns, and at most two binary splits along a branch (at most four descendant leaves per generation).',
      '3. Stage 3: SL Pointer Advancement & Dynamic SID Write — 17-slot source allocation, decrement/write at relays, exact direct-delivery compaction and one first-arrival reverse-array ACK per generation with deterministic pointer decrements.',
      '4. Stage 4: L3 Link-Down Fast Failover & Table Aging — immediate neighbor invalidation, repair flag, pre-transmission pointer restoration, DATA-only bypass-cooldown probe and best-candidate relay forwarding; failed EXPLORE branches retry the same generation without cloning. The NoFastFailover variant retains stale membership until HELLO timeout.',
      '', '## Baseline implementation choices','',
      'The specification names baseline mechanisms without prescribing complete protocol standards. These are pure-L3 engineering implementations, not standards-conformance implementations or calibrated production stacks:',
      '', '- OSPF-SRv6 originates neighbor LSAs every 2 s, batches pending flood records for 10 ms into multicast packets with every record byte charged, caches shortest-path trees for 1 s, suppresses sequence duplicates and uses a local distributed LS database to form shortest source routes. On link failure a connected alternate with a local LS route excluding the repair node installs a remaining SRH; one shared reverse search supplies all alternate tails. This is an LFA approximation; it does not implement a complete TI-LFA repair-list computation.',
      '- OLSR-L3 sends 1 s HELLOs and 2 s TC advertisements, computes greedy two-hop MPR relays and forwards data by local shortest paths. TC carries the advertising node’s adjacency list; this is broader than standard selector-only TC contents.',
      '- AODV-L3 floods duplicate-suppressed RREQs, installs scalar reverse hops on first-arriving RREQs and returns hop-by-hop RREPs to install next hops, uses 8 s route expiry, 500 ms discovery cooldown and sends RERR to upstream precursors when data encounters an unreachable next hop; only affected sources rediscover. Destination sequence freshness and expanding-ring timers are simplified.',
      '- Q-Routing-L3 uses η=0.3, ε=0.1 and a 10 ms unlearned estimate; each received data hop returns a charged L3 feedback packet containing measured hop delay and the receiver’s minimum estimate. HELLO and feedback do not recursively generate Q feedback.',
      '- AntHocNet-L3 uses reactive forward ants with at most two successors per relay, single-path proactive ants every 2 s for active destinations, reverse-path backward ants, hop-weighted pheromone reinforcement, 0.9 periodic evaporation and charged neighbor diffusion. These are explicit engineering parameters rather than a full reproduction of one AntHocNet implementation.',
      '', 'All control transmissions, including flooded copies, replies, HELLOs, Q feedback and pheromone diffusion, incur the same queue and serialization costs. Control metadata has explicitly charged wire bytes in addition to IPv6 and the modeled SRH. Integer node identifiers represent SIDs; the uSID comparison changes stride accounting to 4 bytes and does not emulate an interoperable compressed-SID endpoint behavior.',
      '', '## Metrics and uncertainty','',
      'PDR is unique delivered payloads / generated payloads. Delay includes source pending time and all queues and is reported only for delivered payloads. Each table cell is the arithmetic mean of per-seed metrics; p95 is the nearest-rank per-seed p95, then averaged (not a pooled percentile). The JSON includes per-metric 95% seed confidence intervals and paired proposed-minus-comparator differences; ten-seed intervals use Student t(9)=2.262. Control overhead counts actual on-wire hop transmissions during the whole 50 s horizon. Drop counters are packet-event diagnostics and can include control copies or rebuffered attempts; they are not unique payload loss counts.',
      '', 'Recovery is an operational cohort metric: for each down event compare eventual PDR of one-second generation cohorts with 90% of the preceding four-second cohort PDR. Report the completion time of the first two consecutive qualifying cohorts within ten seconds. Zero pre-fault delivery or no qualifying pair is censored (null). This is not a per-route convergence timer, and continued disconnection may cause permanent censoring. A nonzero minimum of 2 s comes from the two-cohort definition. Recovery confidence intervals do not treat repeated faults within a seed as independent evidence; observed means are descriptive.',
      '', '## Scenario results','',
    ]
    def fmt(x,digits=2):return '—' if x is None else f'{x:.{digits}f}'
    for scenario,protocols in groups.items():
        lines += [f'### {scenario}','', '| Protocol | PDR % | Mean delay ms | p95 delay ms | Control packets | Control bytes | Recovery s (censored/events) |',
          '|---|---:|---:|---:|---:|---:|---:|']
        for protocol,g in protocols.items():
            rec=g['recovery_s_observed']['mean']
            lines.append(f"| {protocol} | {100*g['pdr']['mean']:.2f} | {fmt(g['mean_delay_ms']['mean'])} | {fmt(g['p95_delay_ms']['mean'])} | {g['control_packets']['mean']:.0f} | {g['control_bytes']['mean']:.0f} | {fmt(rec)} ({g['recovery_censored']}/{g['recovery_fault_events']}) |")
        lines.append('')
    lines += ['## Paired ablation comparisons','', 'Positive ΔPDR favors full INC-SRv6. Negative Δcontrol means full INC-SRv6 sent fewer control bytes. Intervals span the ten paired seeds.', '',
              '| Scenario | Comparator | ΔPDR percentage points ±95% CI | Δcontrol bytes |','|---|---|---:|---:|']
    for scenario,comparators in summary['paired_proposed_minus_comparator'].items():
        for protocol,g in comparators.items():
            if not protocol.startswith('INC-SRv6-'):continue
            p=g['pdr'];ci=p['ci95_halfwidth']
            lines.append(f"| {scenario} | {protocol} | {100*p['mean']:.2f} ± {fmt(100*ci if ci is not None else None)} | {g['control_bytes']['mean']:.0f} |")
    lines += ['', '## Evidence-based findings','']
    if all('INC-SRv6' in g for g in groups.values()):
        for scenario,g in groups.items():
            full=g['INC-SRv6']['pdr']['mean']
            best=max(g,key=lambda p:g[p]['pdr']['mean'])
            lines.append(f"- {scenario}: INC-SRv6 PDR {full*100:.2f}%; highest mean PDR is {best} ({g[best]['pdr']['mean']*100:.2f}%). Mean geometric degree is {g['INC-SRv6']['time_average_geometric_degree']['mean']:.2f}.")
        inc=[g['INC-SRv6']['pdr']['mean'] for g in groups.values()]
        lines += ['',f'INC-SRv6 scenario mean PDR ranges from {100*min(inc):.2f}% to {100*max(inc):.2f}%. The measured ranking is specific to this sparse, mobile, relay-fault workload. It does not establish universal protocol superiority.']
    lines += ['', '## CPU microbenchmark','']
    bench=Path(out)/'microbenchmark.json'
    if bench.exists():
        b=json.loads(bench.read_text())
        lines += [f"Host `{b['host']}`, Python {b['python']}, {b['iterations']} iterations per repeat, {b['repeats']} measured repeats after one warm-up. Clock: process CPU time.",'','| Pipeline case | ns/packet (median) | Mpps |','|---|---:|---:|']
        for name,v in b['results'].items():lines.append(f"| {name} | {v['median_ns_per_packet']:.1f} | {v['Mpps']:.5f} |")
    else:lines.append('Microbenchmark output is absent; run scripts/benchmark_srh_pipeline.py and regenerate this report.')
    lines += ['', 'The microbenchmark includes Python object copying and table operations, and excludes DES event scheduling, NIC I/O and real hardware SRH processing. Mpps is only the reciprocal of measured CPU time and is not network forwarding capacity.',
              '', '## Limitations and interpretation','',
              'SRv6 wire sizes charge only populated SRH SIDs (16-byte SID or 4-byte uSID stride); reserved empty slots are local capacity. Non-SRv6 DATA charges 40-byte IPv6 plus 512-byte payload. HELLO and other baseline controls charge IPv6 plus explicit protocol body bytes. Multicast uses a sender FIFO, one serialization charge, independent receiver copies and current-link delivery checks. LSA/TC batching models no MTU fragmentation. The 16-hop stack bounds exploration; disconnected flows, stale neighbors and early convergence suppression can prevent delivery. Pending queues hold at most 64 payloads per destination per router, evict oldest on overflow, and expire waits greater than 1 s on maintenance ticks and before release. The 10 s drain is finite and remaining pending payloads count as undelivered. A source without a confident route retries discovery on a 250 ms maintenance tick as well as on new arrivals. INC-SRv6 sources require confidence strictly above 0.51; relays forward through their best loop-free candidate and probe when unconfident. Source EXPLORE packets use least-probed neighbor ranking even when confident; confident relay EXPLORE packets retain one best next hop. Generation IDs are collision-free 32-bit counters within each simulated run, mapped to the originating request metadata rather than bit-packing three unbounded node/sequence fields.',
              '', 'No MAC contention, radio interference, energy, heterogeneous capacity, packet corruption, hardware acceleration, production control-plane implementation cost or security behavior is modeled. Mobility is deterministic seeded random waypoint with continuous leg boundaries; failure victims exclude every flow endpoint; central faults select highest-degree relays at t=15 s, area victims are nearest a seeded router position, and churn cohorts are independently seeded samples per outage. These choices must accompany reuse of the results.',
              '', 'Raw per-seed records under results/runs/ permit auditing overhead, delivery cohorts, censoring and failure diagnostics. results/campaign_summary.json contains provenance, aggregation and paired confidence intervals. No LaTeX manuscript is produced.','']
    (Path(out)/'ANALYSIS_REPORT.md').write_text('\n'.join(lines))

def main():
    p=argparse.ArgumentParser();p.add_argument('--workers',type=int,default=min(44,os.cpu_count() or 1))
    p.add_argument('--seeds',type=int,nargs='+',default=list(range(1001,1011)))
    p.add_argument('--scenarios',nargs='+',choices=SCENARIOS,default=list(SCENARIOS))
    p.add_argument('--protocols',nargs='+',choices=PROTOCOLS,default=list(PROTOCOLS))
    p.add_argument('--output',default='results');p.add_argument('--resume',action='store_true');p.add_argument('--analyze-only',action='store_true')
    a=p.parse_args();start=time.monotonic();source_hash=fingerprint();rows=[]
    if a.analyze_only:
        for scenario in a.scenarios:
            for seed in a.seeds:
                for protocol in a.protocols:
                    r=json.loads((Path(a.output)/'runs'/scenario/str(seed)/(protocol+'.json')).read_text())
                    if r['source_sha256']!=source_hash:raise RuntimeError('stale source fingerprint')
                    rows.append(r)
    else:
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            jobs={pool.submit(worker,sc,seed,a.protocols,a.output,source_hash,a.resume):(sc,seed) for sc in a.scenarios for seed in a.seeds}
            for job in as_completed(jobs):
                result,elapsed=job.result();rows.extend(result)
                print(f'{jobs[job]}: {len(result)} protocols, {elapsed:.1f}s; completed {len(rows)} runs',flush=True)
    groups,paired=aggregate(rows)
    summary={'schema_version':SCHEMA,'source_sha256':source_hash,'host':platform.node(),'python':platform.python_version(),
             'workers':a.workers,'seeds':a.seeds,'protocols':a.protocols,'completed_runs':len(rows),
             'wall_seconds':time.monotonic()-start,'scenarios':groups,'paired_proposed_minus_comparator':paired,
             'configuration':{'nodes':200,'radius_m':220,'duration_s':40,'drain_s':10,'flows':40,'packets_per_second_per_flow':8,'payload_bytes':512,'link_bps':10000000,'processing_us':20,'max_queue_packets':128}}
    # Preserve actual campaign runtime when only refreshing report after benchmark.
    prior=Path(a.output)/'campaign_summary.json'
    if a.analyze_only and prior.exists():summary['wall_seconds']=json.loads(prior.read_text())['wall_seconds']
    atomic(prior,summary);report(summary,a.output)
    print(f"Wrote {prior} and {Path(a.output)/'ANALYSIS_REPORT.md'}",flush=True)
if __name__=='__main__':main()
