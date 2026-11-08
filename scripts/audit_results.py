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
    sample=json.loads((root/'runs/S10_HighSpeed_Churn_20pct/1001/INC-SRv6.json').read_text())
    small=json.loads((root/'runs/S10_HighSpeed_Churn_20pct/1001/INC-SRv6-SmallStep.json').read_text())
    before=json.loads((root/'second_audit_before.json').read_text())
    old=before['protocols']['INC-SRv6']
    old_small=before['protocols']['INC-SRv6-SmallStep']
    assert old['generated']==sample['generated']==old_small['generated']==small['generated']
    lines=['# Engineering audit corrections', '',
           f"Source SHA-256: `{result['source_sha256']}`. {result['unit_tests_passed']} unit tests passed on node09; {result['protocol_runs_checked']} campaign records passed artifact validation.", '',
           '## Implemented corrections and regression coverage', '',
           '| Correction | Implementation | Regression evidence |',
           '|---|---|---|',
           '| First arriving branches and short-route protection | Deduplicate generation/direction/target; retain hop distance; block longer confident-route replacement outside repair; one destination ACK per generation after learning every branch. | `test_first_generation_branch_and_shorter_confident_route`, `test_destination_ack_once_but_all_branches_learn`, `test_removed_neighbor_discards_hop_distance` |',
           '| Active routes, new neighbors and relay discovery | DATA suffix learning, forwarding freshness with a 250 ms activity window, capped new priors preserving confidence, 50 ms source / 250 ms relay cooldowns. | `test_data_suffix_learning_and_active_refresh`, `test_idle_route_ages_after_activity_stops`, `test_neighbor_prior_preserves_margin_and_uniform_unconfident`, `test_relay_and_source_probe_cooldowns` |',
           '| Multicast and cached shortest paths | One charged multicast frame for HELLO/LSA/TC/RREQ; 10 ms LS record batches; 1 s graph snapshots; shared forward/reverse trees for route and LFA queries. | `test_multicast_once_delivers_all_and_copies_are_isolated`, `test_multicast_rechecks_sender_and_inflight_links`, `test_rreq_and_lsa_are_single_multicast`, `test_spf_batches_and_all_destinations_share_tree`, `test_lfa_neighbor_queries_share_reverse_trees`, `test_lsa_batch_charges_all_records_and_waits_ten_ms` |',
           '| Protected endpoints | Generate flows first and select every outage cohort from non-endpoint relays. | `test_faults_exclude_all_endpoints_and_preserve_counts`, `test_fault_counts_and_determinism` |',
           '| Correct wire bytes | Non-SRv6 DATA is IPv6 plus payload; SRv6 charges populated SIDs; the 16-hop logical budget remains. | `test_protocol_specific_data_wire_bytes`, `test_direct_compaction_and_wire_size`, all 1,100 records checked for protocol-specific byte bounds |',
           '| Exploration retry | Failed EXPLORE reuses its generation with zero budget; only DATA failure bypasses discovery cooldown. | `test_explore_failure_keeps_generation_and_disables_cloning` |',
           '| Bounded DATA waiting | 64 packets per destination; waits over 1 s expire on ticks and before release; sources require confidence strictly above 0.51; relays forward best-effort and probe. | `test_all_pending_queues_bound_expire_on_tick_and_release`, `test_source_strict_gate_and_relay_best_effort`, `test_no_candidate_buffers_only_source_data` |',
           '| Neighbor exploration coverage | Rank by destination/neighbor probe count, rounded descending weight and seeded random ties; count every selected exploratory branch. Confident sources still explore directions; confident relays preserve budget. | `test_explore_round_robin_covers_neighbors`, `test_explore_equal_weights_use_seeded_random_ties`, `test_confident_explore_preserves_budget` |',
           '| Pure hop-by-hop AODV-L3 | Scalar reverse hops; hop-by-hop RREP and DATA; upstream RERR and source-only rediscovery. | `test_aodv_request_scalar_reverse_and_reply_drop`, `test_aodv_data_ignores_suffix_and_uses_only_hop_limit`, `test_aodv_relay_error_reaches_source_without_relay_request`, `test_aodv_reply_hop_limit_bounds_transient_reverse_loops` |',
           '', '## S10 / seed 1001 diagnostic', '',
           f"Before values are preserved in `second_audit_before.json` from the same scenario/seed artifacts in Git commit `{before['commit']}` (source SHA-256 `{old['source_sha256']}`). Both runs generated {sample['generated']} payloads. The audit changes and final source-gating and exploration correction were applied together relative to this historical snapshot, so this is not a controlled single-factor ablation. The table uses raw seed-1001 PDR and p95 values.", '',
           '| Metric | Pre-audit seed 1001 | Fresh seed 1001 |', '|---|---:|---:|',
           f"| Control transmissions | {old['control_packets']} | {sample['control_packets']} |",
           f"| `srh_sl_exhausted` drop events | {old['drop_events'].get('srh_sl_exhausted',0)} | {sample['drop_events'].get('srh_sl_exhausted',0)} |",
           f"| Exploration origins | {old['stats'].get('explorations_originated',0)} | {sample['stats'].get('explorations_originated',0)} |",
           f"| Full INC-SRv6 PDR (%) | {100*old['pdr']:.2f} | {100*sample['pdr']:.2f} |",
           f"| SmallStep p95 delay (ms) | {old_small['p95_delay_ms']:.2f} | {small['p95_delay_ms']:.2f} |",
           f"| SmallStep PDR (%) | {100*old_small['pdr']:.2f} | {100*small['pdr']:.2f} |",
           f"| SmallStep control transmissions | {old_small['control_packets']} | {small['control_packets']} |", '',
           f"Fresh PDR: {100*sample['pdr']:.2f}% ({sample['delivered']}/{sample['generated']}). Exploration origins: {sample['stats'].get('explorations_originated',0)}. Drop-event counts include control traffic and do not equal lost payload counts. Remaining bounded-stack drops are reported rather than suppressed.", '',
           f"Pending timeout events: INC-SRv6 {sample['drop_events'].get('pending_timeout',0)}, SmallStep {small['drop_events'].get('pending_timeout',0)}. The 1 s limit applies to each router wait; end-to-end delay can include multiple waits. Stack-exhaustion counters include EXPLORE control branches and cannot alone quantify DATA losses.", '',
           '## Runtime acceptance measurement', '',
           'The correctness and artifact checks passed. The requested link-state runtime of less than 1.5 seconds is a separate acceptance condition; multicast, batching and tree caching do not by themselves establish that it is met.', '',
           '| Isolated full 50 s simulation | Wall seconds | Under 1.5 s |', '|---|---:|---|']
    for row in diagnostic['results']:
        lines.append(f"| {row['protocol']} | {row['wall_seconds']:.3f} | {row['under_1_5s']} |")
    lines += ['', f"Isolated target met: **{diagnostic['under_1_5s_target_met']}**. See `runtime_diagnostic.json` for host, interpreter, source and timing scope. Campaign wall times in `validation.json` include concurrent-worker contention and are reported separately.", '',
              'The diagnostic profile in `link_state_profile.txt` was collected with cProfile during the concurrent campaign, so its timings include instrumentation and contention. It records 14,848,766 LS record install calls and 731,296 ingress calls versus 31,465 tree lookups. Multicast record processing remains substantial after tree caching; this profile does not establish a sub-1.5-second full-simulation runtime.', '',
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
        assert row['under_1_5s']==(row['wall_seconds']<1.5)
    assert diagnostic['under_1_5s_target_met']==all(row['under_1_5s'] for row in diagnostic['results'])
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
                if protocol=='AODV-L3':
                    assert r['drop_events'].get('srh_sl_exhausted',0)==0
                    assert r['drop_events'].get('route_loop',0)==0
                if protocol.startswith('INC-SRv6') or protocol=='AODV-L3':
                    assert r['drop_events'].get('pending_at_horizon',0)==0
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
                'runs_under_1_5s':sum(t<1.5 for t in v),'runs':len(v)} for p,v in timing.items()}
    result={'status':'passed','scope':'Artifact integrity, pairing, accounting and microbenchmark checks; runtime target reported separately.','protocol_runs_checked':expected,'generated_payloads_across_all_runs':generated_total,
            'delivered_payloads_across_all_runs':delivered_total,'source_sha256':summary['source_sha256'],
            'link_state_runtime_diagnostics':runtime,
            'link_state_under_1_5s_target_met':all(all(t<1.5 for t in v) for v in timing.values()),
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
