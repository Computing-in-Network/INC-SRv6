#!/usr/bin/env python3
"""Audit complete campaign artifacts without rerunning simulation workloads."""
import argparse
import json
import re
import statistics
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from inc_srv6 import PROTOCOLS
from inc_srv6.topology import SCENARIOS
from run_campaign import fingerprint

def write_fix_report(root, result, diagnostic):
    sample=json.loads((root/'runs/S1_Cruise_15mps/1001/INC-SRv6.json').read_text())
    lines=['# Engineering audit corrections', '',
           f"Source SHA-256: `{result['source_sha256']}`. {result['unit_tests_passed']} unit tests passed on node09; {result['protocol_runs_checked']} campaign records passed artifact validation.", '',
           '## Implemented corrections and regression coverage', '',
           '| Correction | Implementation | Regression evidence |',
           '|---|---|---|',
           '| First arriving branches and short-route protection | Deduplicate generation/direction/target; retain hop distance; block longer confident-route replacement outside repair; one destination ACK per generation after learning every branch. | `test_first_generation_branch_and_shorter_confident_route`, `test_destination_ack_once_but_all_branches_learn`, `test_removed_neighbor_discards_hop_distance` |',
           '| Active routes, new neighbors and relay discovery | DATA suffix learning, forwarding freshness with a 250 ms activity window, capped new priors preserving confidence, 50 ms source / 250 ms relay cooldowns. | `test_data_suffix_learning_and_active_refresh`, `test_idle_route_ages_after_activity_stops`, `test_neighbor_prior_preserves_margin_and_uniform_unconfident`, `test_relay_and_source_probe_cooldowns` |',
           '| Multicast and cached shortest paths | One charged multicast frame for HELLO/LSA/TC/RREQ; 10 ms LS record batches; 500 ms graph snapshots; shared forward/reverse trees for route and LFA queries. | `test_multicast_once_delivers_all_and_copies_are_isolated`, `test_multicast_rechecks_sender_and_inflight_links`, `test_rreq_and_lsa_are_single_multicast`, `test_spf_batches_and_all_destinations_share_tree`, `test_lfa_neighbor_queries_share_reverse_trees`, `test_lsa_batch_charges_all_records_and_waits_ten_ms` |',
           '| Protected endpoints | Generate flows first and select every outage cohort from non-endpoint relays. | `test_faults_exclude_all_endpoints_and_preserve_counts`, `test_fault_counts_and_determinism` |',
           '| Correct wire bytes | Non-SRv6 DATA is IPv6 plus payload; SRv6 charges populated SIDs; the 16-hop logical budget remains. | `test_protocol_specific_data_wire_bytes`, `test_direct_compaction_and_wire_size`, all 1,100 records checked for protocol-specific byte bounds |', '',
           '## S1 / seed 1001 diagnostic', '',
           'The before values below are quoted from the user audit, not reproduced from archived old code. Changes include both routing behavior and corrected multicast accounting, so this is not a controlled single-factor ablation.', '',
           '| Metric | User-audited preliminary run | Fresh run |', '|---|---:|---:|',
           f"| Control transmissions | 310820 | {sample['control_packets']} |",
           f"| `srh_sl_exhausted` drop events | 2452 | {sample['drop_events'].get('srh_sl_exhausted',0)} |", '',
           f"Fresh PDR: {100*sample['pdr']:.2f}% ({sample['delivered']}/{sample['generated']}). Exploration origins: {sample['stats'].get('explorations_originated',0)}. Drop-event counts include control traffic and do not equal lost payload counts. Remaining bounded-stack drops are reported rather than suppressed.", '',
           '## Runtime acceptance remains open', '',
           'The correctness and artifact checks passed. The requested link-state runtime of less than two seconds is a separate acceptance condition; multicast, batching and tree caching do not by themselves establish that it is met.', '',
           '| Isolated full 50 s simulation | Wall seconds | Under 2 s |', '|---|---:|---|']
    for row in diagnostic['results']:
        lines.append(f"| {row['protocol']} | {row['wall_seconds']:.3f} | {row['under_2s']} |")
    lines += ['', f"Isolated target met: **{diagnostic['under_2s_target_met']}**. See `runtime_diagnostic.json` for host, interpreter, source and timing scope. Campaign wall times in `validation.json` include concurrent-worker contention and are reported separately.", '',
              'The SRH array represents logical pointer capacity; omitted empty slots are a wire-size model, not an interoperable RFC packet encoder. Full scenario tables, paired seed comparisons, recovery censoring and model limits are in [ANALYSIS_REPORT.md](ANALYSIS_REPORT.md). No LaTeX paper was written.', '']
    (root/'AUDIT_FIX_REPORT.md').write_text('\n'.join(lines))

def audit(root):
    root=Path(root);summary=json.loads((root/'campaign_summary.json').read_text())
    benchmark=json.loads((root/'microbenchmark.json').read_text())
    diagnostic=json.loads((root/'runtime_diagnostic.json').read_text())
    assert benchmark['source_sha256']==summary['source_sha256']==fingerprint()
    assert diagnostic['source_sha256']==summary['source_sha256']
    test_log=(root/'unit_tests.txt').read_text()
    test_match=re.search(r'Ran (\d+) tests',test_log)
    assert test_match and test_log.rstrip().endswith('OK'),'unit tests did not pass'
    assert {row['protocol'] for row in diagnostic['results']}=={'OSPF-SRv6','OLSR-L3'}
    for row in diagnostic['results']:
        raw=json.loads((root/'runs/S1_Cruise_15mps/1001'/(row['protocol']+'.json')).read_text())
        assert row['pdr']==raw['pdr'] and row['control_packets']==raw['control_packets']
        assert row['under_2s']==(row['wall_seconds']<2)
    assert diagnostic['under_2s_target_met']==all(row['under_2s'] for row in diagnostic['results'])
    timing={p:[] for p in ('OSPF-SRv6','OLSR-L3')}
    expected=len(SCENARIOS)*10*len(PROTOCOLS)
    assert summary['completed_runs']==expected,(summary['completed_runs'],expected)
    assert set(summary['scenarios'])==set(SCENARIOS)
    assert summary['seeds']==list(range(1001,1011))
    assert set(summary['protocols'])==set(PROTOCOLS)
    generated_total,delivered_total=0,0
    for scenario in SCENARIOS:
        for seed in range(1001,1011):
            reference=None
            for protocol in PROTOCOLS:
                p=root/'runs'/scenario/str(seed)/(protocol+'.json')
                r=json.loads(p.read_text())
                assert (r['scenario'],r['seed'],r['protocol'])==(scenario,seed,protocol)
                assert r['source_sha256']==summary['source_sha256']
                assert 0<=r['delivered']<=r['generated']
                assert r['pdr']==r['delivered']/r['generated']
                assert sum(x[0] for x in r['delivery_cohorts'].values())==r['generated']
                assert sum(x[1] for x in r['delivery_cohorts'].values())==r['delivered']
                assert r['control_bytes']>=r['control_packets']*40
                count=r['data_tx_packets'];size=r['data_tx_bytes']
                if protocol.startswith('INC-SRv6') or protocol=='OSPF-SRv6':
                    low,high=(568,628) if protocol.endswith('uSID') else (592,832)
                    assert low*count<=size<=high*count
                else:assert size==552*count,'non-SRv6 DATA must not carry dummy SRH slots'
                if protocol in timing:timing[protocol].append(r['wall_seconds'])
                if r['delivered']:
                    assert 0<=r['mean_delay_ms']<=50000
                    assert 0<=r['p95_delay_ms']<=50000
                else:assert r['mean_delay_ms'] is None and r['p95_delay_ms'] is None
                current=(r['generated'],r['time_average_geometric_degree'])
                if reference is None:reference=current
                assert current==reference,'protocol traffic/topology pairing differs'
                if protocol=='INC-SRv6-NoClone':assert r['stats'].get('clone_operations',0)==0
                if protocol=='INC-SRv6-NoFastFailover':assert r['stats'].get('fast_failovers',0)==0
                generated_total+=r['generated'];delivered_total+=r['delivered']
    for case,v in benchmark['results'].items():
        assert v['median_ns_per_packet']>0 and v['Mpps']>0
        assert len(v['samples_ns_per_packet'])==benchmark['repeats']
        assert abs(v['Mpps']*v['median_ns_per_packet']-1000)<1e-6
    assert benchmark['results']['four_stage_link_down']['last_repeat_counters']['fast_failovers']==benchmark['iterations']
    assert (root/'ANALYSIS_REPORT.md').stat().st_size>5000
    runtime={p:{'min_s':min(v),'median_s':statistics.median(v),'max_s':max(v),
                'runs_under_2s':sum(t<2 for t in v),'runs':len(v)} for p,v in timing.items()}
    result={'status':'passed','scope':'Artifact integrity, pairing, accounting and microbenchmark checks; runtime target reported separately.','protocol_runs_checked':expected,'generated_payloads_across_all_runs':generated_total,
            'delivered_payloads_across_all_runs':delivered_total,'source_sha256':summary['source_sha256'],
            'link_state_runtime_diagnostics':runtime,
            'link_state_under_2s_target_met':all(all(t<2 for t in v) for v in timing.values()),
            'unit_tests_passed':int(test_match.group(1)),
            'isolated_link_state_runtime_diagnostic':diagnostic,
            'checks':['full scenario/seed/protocol coverage','source fingerprint consistency','paired traffic and topology',
                      'delivery cohort conservation','PDR and delay bounds','protocol-specific DATA wire bytes and control lower bounds',
                      'disabled clone/failover ablations','production microbenchmark counters and reciprocal rates','analysis report present',
                      'unit-test pass log','isolated link-state timing and deterministic campaign agreement']}
    write_fix_report(root,result,diagnostic)
    (root/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--results',default='results');a=p.parse_args()
    print(json.dumps(audit(a.results),indent=2))
