#!/usr/bin/env python3
"""Compatibility entry point for the publication vector schematics.

Run on node09 as required by AGENTS.md. Keep one generator so older commands
cannot overwrite the simplified figures with the previous crowded layouts.
"""
from plot_clean_schematics import scenario, mechanism, discovery, failover


def main():
    scenario()
    mechanism()
    discovery()
    failover()


if __name__ == '__main__':
    main()
