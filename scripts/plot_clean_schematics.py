#!/usr/bin/env python3
"""No-op protection stub for curated INC-SRv6 mechanism figures.

The publication mechanism diagrams (fig1_uav_srv6_scenario, fig2_srh_pointer_mechanism,
fig4_stage2_discovery, fig5_stage4_failover) are curated publication assets stored
directly in paper/figures/ (with slide-deck variants in paper/figures/ppt_version/).
This script intentionally does not overwrite them.
"""


def scenario() -> None:
    pass


def mechanism() -> None:
    pass


def discovery() -> None:
    pass


def failover() -> None:
    pass


def main() -> None:
    print(
        "Curated mechanism figures in paper/figures/ are up to date (protected from overwrite)."
    )


if __name__ == "__main__":
    main()
