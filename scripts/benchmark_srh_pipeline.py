#!/usr/bin/env python3
"""Production routing-pipeline CPU microbenchmark; excludes queues and NIC I/O."""
import argparse
from collections import Counter
import json
import os
import platform
import random
import statistics
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from inc_srv6.packet import Packet
from inc_srv6.protocols import INCRouter
from run_campaign import fingerprint

class PipelineHarness:
    """Immediate egress checks exercise production Stage 4 without DES overhead."""
    def __init__(self):
        self.now=0.
        self.rng=random.Random(1001)
        self.stats=Counter()
        self.counter=10000000
        self.blocked=None
        self.router=INCRouter(self,2,'INC-SRv6')
        self.router.table.discover([1,3,4,5],0)

    def gen(self):
        self.counter+=1
        return self.counter

    def send(self,u,v,p,rollback=None):
        self.stats['egress_checks']+=1
        if v==self.blocked:
            self.router.unreachable(v,p,rollback)
        else:
            self.stats['successful_egress_checks']+=1

    def drop(self,p,reason):self.stats['drops']+=1

def measure(iterations,repeats):
    results={}
    for case in ('four_stage_forward','four_stage_link_down','ack_suffix_and_pointer'):
        samples=[]
        for repeat in range(repeats+1):
            harness=PipelineHarness();router=harness.router
            p=Packet.originate(0,9,gen=1);p.advance(1);p.advance(2)
            if case=='ack_suffix_and_pointer':p.advance(9);p=p.ack()
            cpu_start=time.process_time_ns()
            for i in range(iterations):
                harness.now=i*1e-6
                q=p.clone();q.srh.tag_gen_id=i
                if case=='four_stage_link_down':
                    # Include rediscovery/preparation in timing; a stale high-weight
                    # next hop forces the real invalidation, pointer rollback,
                    # bypass-cooldown exploration and alternate forwarding path.
                    router.table.discover([3],harness.now)
                    router.table.repair.discard(9)
                    w=router.table.read(9,harness.now)
                    for v in w:w[v]=float(v==3)
                    harness.blocked=3
                sender=9 if case=='ack_suffix_and_pointer' else 1
                router.receive(sender,q)
                if i%4096==4095:
                    router.table.seen.clear();router.forwarded.clear()
            elapsed=time.process_time_ns()-cpu_start
            if repeat:samples.append(elapsed/iterations)
        median=statistics.median(samples)
        results[case]={'median_ns_per_packet':median,'Mpps':1000/median,'samples_ns_per_packet':samples,
                       'last_repeat_counters':dict(harness.stats)}
    return results

def main():
    p=argparse.ArgumentParser();p.add_argument('--iterations',type=int,default=20000);p.add_argument('--repeats',type=int,default=7)
    p.add_argument('--output',default='results/microbenchmark.json');a=p.parse_args()
    if a.iterations<1 or a.repeats<1:p.error('iterations and repeats must be positive')
    out={'source_sha256':fingerprint(),'host':platform.node(),'python':platform.python_version(),'machine':platform.machine(),'logical_cpus':os.cpu_count(),
         'clock':'process_time_ns','iterations':a.iterations,'repeats':a.repeats,'warmup_repeats':1,
         'scope':'Production INCRouter.receive/forward/unreachable, including copy, learning, confidence/cloning, pointer mutation and immediate egress membership checks; excludes event heap, serialization, queues and NIC I/O. Link-down timing includes stale-route preparation.',
         'results':measure(a.iterations,a.repeats)}
    Path(a.output).parent.mkdir(parents=True,exist_ok=True)
    Path(a.output).write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
if __name__=='__main__':main()
