#!/usr/bin/env python3
"""Notice script for INC-SRv6 mechanism figures.

The publication mechanism diagrams (fig1_uav_srv6_scenario, fig2_srh_pointer_mechanism,
fig4_stage2_discovery, fig5_stage4_failover) are curated publication assets stored
directly in paper/figures/ (with slide-deck variants in paper/figures/ppt_version/).
To regenerate the four experimental data plots from results/campaign_summary.json,
run: python3 scripts/plot_paper_figures.py
"""


def main() -> None:
    print(
        "Mechanism diagrams (fig1, fig2, fig4_stage2_discovery, fig5_stage4_failover) "
        "are curated assets in paper/figures/ and are protected from overwrite."
    )


if __name__ == "__main__":
    main()
