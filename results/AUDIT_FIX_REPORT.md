# Engineering audit corrections

Source SHA-256: `da12d21122c9a38c21ea59a4fd63fbf9fa354ff53ad5d9e5bb62c64851ccbf6c`. 52 unit tests passed on node09; 1100 campaign records passed artifact validation.

## Implemented corrections and regression coverage

| Correction | Implementation | Regression evidence |
|---|---|---|
| First arriving branches and short-route protection | Deduplicate generation/direction/target; retain hop distance; block longer confident-route replacement outside repair; one destination ACK per generation after learning every branch. | `test_first_generation_branch_and_shorter_confident_route`, `test_destination_ack_once_but_all_branches_learn`, `test_removed_neighbor_discards_hop_distance` |
| Active routes, new neighbors and relay discovery | DATA suffix learning, forwarding freshness with a 250 ms activity window, capped new priors preserving confidence, 50 ms source / 250 ms relay cooldowns. | `test_data_suffix_learning_and_active_refresh`, `test_idle_route_ages_after_activity_stops`, `test_neighbor_prior_preserves_margin_and_uniform_unconfident`, `test_relay_and_source_probe_cooldowns` |
| Multicast and cached shortest paths | One charged multicast frame for HELLO/LSA/TC/RREQ; 10 ms LS record batches; 500 ms graph snapshots; shared forward/reverse trees for route and LFA queries. | `test_multicast_once_delivers_all_and_copies_are_isolated`, `test_multicast_rechecks_sender_and_inflight_links`, `test_rreq_and_lsa_are_single_multicast`, `test_spf_batches_and_all_destinations_share_tree`, `test_lfa_neighbor_queries_share_reverse_trees`, `test_lsa_batch_charges_all_records_and_waits_ten_ms` |
| Protected endpoints | Generate flows first and select every outage cohort from non-endpoint relays. | `test_faults_exclude_all_endpoints_and_preserve_counts`, `test_fault_counts_and_determinism` |
| Correct wire bytes | Non-SRv6 DATA is IPv6 plus payload; SRv6 charges populated SIDs; the 16-hop logical budget remains. | `test_protocol_specific_data_wire_bytes`, `test_direct_compaction_and_wire_size`, all 1,100 records checked for protocol-specific byte bounds |

## S1 / seed 1001 diagnostic

The before values below are quoted from the user audit, not reproduced from archived old code. Changes include both routing behavior and corrected multicast accounting, so this is not a controlled single-factor ablation.

| Metric | User-audited preliminary run | Fresh run |
|---|---:|---:|
| Control transmissions | 310820 | 131072 |
| `srh_sl_exhausted` drop events | 2452 | 1661 |

Fresh PDR: 94.63% (11213/11849). Exploration origins: 5073. Drop-event counts include control traffic and do not equal lost payload counts. Remaining bounded-stack drops are reported rather than suppressed.

## Runtime acceptance remains open

The correctness and artifact checks passed. The requested link-state runtime of less than two seconds is a separate acceptance condition; multicast, batching and tree caching do not by themselves establish that it is met.

| Isolated full 50 s simulation | Wall seconds | Under 2 s |
|---|---:|---|
| OSPF-SRv6 | 19.319 | False |
| OLSR-L3 | 20.677 | False |

Isolated target met: **False**. See `runtime_diagnostic.json` for host, interpreter, source and timing scope. Campaign wall times in `validation.json` include concurrent-worker contention and are reported separately.

The SRH array represents logical pointer capacity; omitted empty slots are a wire-size model, not an interoperable RFC packet encoder. Full scenario tables, paired seed comparisons, recovery censoring and model limits are in [ANALYSIS_REPORT.md](ANALYSIS_REPORT.md). No LaTeX paper was written.
