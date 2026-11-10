# Publication Figures (`paper/figures/`)

1. **Architecture & Mechanism Schematics** (curated publication figures; do not overwrite automatically):
   - `fig1_uav_srv6_scenario.{pdf,png}`: 3D UAV mesh network scenario (`N = 200`, `1500 x 1500 x 300 m`) with central relay outage zone, bounded `EXPLORE` branches, unicast `SRH-ACK` reversal, and confident `DATA` forwarding.
   - `fig2_srh_pointer_mechanism.{pdf,png}`: Dual-zone `SRH.segment_list` and `SL` pointer mechanism across forward exploration/data (`S -> A -> B -> D`) and reverse `SRH-ACK` (`D -> B -> A -> S`).
   - `fig4_stage2_discovery.{pdf,png}`: Stage 2 bounded binary exploration cloning (`split_rem: 2 -> 1 -> 0`) and single-pass confidence gate (`theta = 0.51`).
   - `fig5_stage4_failover.{pdf,png}`: Stage 4 local link-down failover (`R -> B` down, reroute to `E`) and three-step pre-transmission SRH snapshot (`sigma`) restoration.
   - `ppt_version/`: Presentation-friendly high-contrast versions of the mechanism diagrams for slide decks.

2. **Experimental Evaluation Figures** (regenerated from `results/campaign_summary.json`):
   - Run `python3 scripts/plot_paper_figures.py` to regenerate:
     - `fig3_mobility_scaling.{pdf,png,svg}`
     - `fig4_fault_resilience.{pdf,png,svg}`
     - `fig5_overhead_usid.{pdf,png,svg}`
     - `fig6_ablation_study.{pdf,png,svg}`

3. **Manuscript Builds**:
   - Word `.docx`: `python3 scripts/build_inc_srv6_docx.py` -> `paper/INC_SRv6_Electronics_Draft.docx`
   - LaTeX `.pdf`: run `pdflatex` + `bibtex` in `paper/` -> `paper/main.pdf`
