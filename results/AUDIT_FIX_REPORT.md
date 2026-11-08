# Engineering audit corrections

Source SHA-256: `eddfbaba3876af417eb8af6c0d53fb98689665f08ae6a62a5f452b5adf582331`. 64 unit tests passed on node09; 1100 campaign records passed artifact validation.

## Implemented corrections and regression coverage

| Correction | Implementation | Regression evidence |
|---|---|---|
| First arriving branches and short-route protection | Deduplicate generation/direction/target; retain hop distance; block longer confident-route replacement outside repair; one destination ACK per generation after learning every branch. | `test_first_generation_branch_and_shorter_confident_route`, `test_destination_ack_once_but_all_branches_learn`, `test_removed_neighbor_discards_hop_distance` |
| Active routes, new neighbors and relay discovery | DATA suffix learning, forwarding freshness with a 250 ms activity window, capped new priors preserving confidence, 50 ms source / 250 ms relay cooldowns. | `test_data_suffix_learning_and_active_refresh`, `test_idle_route_ages_after_activity_stops`, `test_neighbor_prior_preserves_margin_and_uniform_unconfident`, `test_relay_and_source_probe_cooldowns` |
| Multicast and cached shortest paths | One charged multicast frame for HELLO/LSA/TC/RREQ; 10 ms LS record batches; 1 s graph snapshots; shared forward/reverse trees for route and LFA queries. | `test_multicast_once_delivers_all_and_copies_are_isolated`, `test_multicast_rechecks_sender_and_inflight_links`, `test_rreq_and_lsa_are_single_multicast`, `test_spf_batches_and_all_destinations_share_tree`, `test_lfa_neighbor_queries_share_reverse_trees`, `test_lsa_batch_charges_all_records_and_waits_ten_ms` |
| Protected endpoints | Generate flows first and select every outage cohort from non-endpoint relays. | `test_faults_exclude_all_endpoints_and_preserve_counts`, `test_fault_counts_and_determinism` |
| Correct wire bytes | Non-SRv6 DATA is IPv6 plus payload; SRv6 charges populated SIDs; the 16-hop logical budget remains. | `test_protocol_specific_data_wire_bytes`, `test_direct_compaction_and_wire_size`, all 1,100 records checked for protocol-specific byte bounds |
| Exploration retry | Failed EXPLORE reuses its generation with zero budget; only DATA failure bypasses discovery cooldown. | `test_explore_failure_keeps_generation_and_disables_cloning` |
| Bounded DATA waiting | 64 packets per destination; waits over 1 s expire on ticks and before release; sources require confidence strictly above 0.51; relays forward best-effort and probe. | `test_all_pending_queues_bound_expire_on_tick_and_release`, `test_source_strict_gate_and_relay_best_effort`, `test_no_candidate_buffers_only_source_data` |
| Neighbor exploration coverage | Rank by destination/neighbor probe count, rounded descending weight and seeded random ties; count every selected exploratory branch. Confident sources still explore directions; confident relays preserve budget. | `test_explore_round_robin_covers_neighbors`, `test_explore_equal_weights_use_seeded_random_ties`, `test_confident_explore_preserves_budget` |
| Pure hop-by-hop AODV-L3 | Scalar reverse hops; hop-by-hop RREP and DATA; upstream RERR and source-only rediscovery. | `test_aodv_request_scalar_reverse_and_reply_drop`, `test_aodv_data_ignores_suffix_and_uses_only_hop_limit`, `test_aodv_relay_error_reaches_source_without_relay_request`, `test_aodv_reply_hop_limit_bounds_transient_reverse_loops` |

## S10 / seed 1001 diagnostic

Before values are preserved in `second_audit_before.json` from the same scenario/seed artifacts in Git commit `e80e012618b6c056bbf7702978ec600e38388679` (source SHA-256 `da12d21122c9a38c21ea59a4fd63fbf9fa354ff53ad5d9e5bb62c64851ccbf6c`). Both runs generated 11849 payloads. The audit changes and final source-gating and exploration correction were applied together relative to this historical snapshot, so this is not a controlled single-factor ablation. The table uses raw seed-1001 PDR and p95 values.

| Metric | Pre-audit seed 1001 | Fresh seed 1001 |
|---|---:|---:|
| Control transmissions | 370020 | 156879 |
| `srh_sl_exhausted` drop events | 5100 | 2116 |
| Exploration origins | 13952 | 5662 |
| Full INC-SRv6 PDR (%) | 93.48 | 92.89 |
| SmallStep p95 delay (ms) | 8020.82 | 684.84 |
| SmallStep PDR (%) | 93.75 | 30.15 |
| SmallStep control transmissions | 689156 | 328290 |

Fresh PDR: 92.89% (11007/11849). Exploration origins: 5662. Drop-event counts include control traffic and do not equal lost payload counts. Remaining bounded-stack drops are reported rather than suppressed.

Pending timeout events: INC-SRv6 240, SmallStep 8215. The 1 s limit applies to each router wait; end-to-end delay can include multiple waits. Stack-exhaustion counters include EXPLORE control branches and cannot alone quantify DATA losses.

## Runtime acceptance measurement

The correctness and artifact checks passed. The requested link-state runtime of less than 1.5 seconds is a separate acceptance condition; multicast, batching and tree caching do not by themselves establish that it is met.

| Isolated full 50 s simulation | Wall seconds | Under 1.5 s |
|---|---:|---|
| OSPF-SRv6 | 17.818 | False |
| OLSR-L3 | 18.857 | False |

Isolated target met: **False**. See `runtime_diagnostic.json` for host, interpreter, source and timing scope. Campaign wall times in `validation.json` include concurrent-worker contention and are reported separately.

The diagnostic profile in `link_state_profile.txt` was collected with cProfile during the concurrent campaign, so its timings include instrumentation and contention. It records 14,848,766 LS record install calls and 731,296 ingress calls versus 31,465 tree lookups. Multicast record processing remains substantial after tree caching; this profile does not establish a sub-1.5-second full-simulation runtime.

The SRH array represents logical pointer capacity; omitted empty slots are a wire-size model, not an interoperable RFC packet encoder. Full scenario tables, paired seed comparisons, recovery censoring and model limits are in [ANALYSIS_REPORT.md](ANALYSIS_REPORT.md). No LaTeX paper was written.
