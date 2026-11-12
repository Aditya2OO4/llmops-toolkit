"""Stack acceptance checks. Each phase adds a module (ci_phaseN.py) and one line here.

    python scripts/ci_stack_check.py --mode advanced   # default: + Prometheus, Loki, Grafana
    python scripts/ci_stack_check.py --mode core       # postgres + server (+ demo profile)

Core runs the checks that need only the server and PostgreSQL (the product UI path); advanced
runs every check, including the Prometheus / Loki / Grafana ones from the backend phases.
"""

from __future__ import annotations

import argparse

import ci_b3
import ci_guard
import ci_map
import ci_notify
import ci_phase1
import ci_phase2
import ci_phase3
import ci_phase4
import ci_phase5
import ci_phase6
import ci_phase7
import ci_phase8
import ci_phase9
import ci_phase10
import ci_phase11
import ci_phase12
import ci_phase13
import ci_ui0
import ci_ui2
import ci_ui3
import ci_ui4
import ci_ui5
import ci_ui6
import ci_ui7
from ci_lib import summary


def core() -> None:
    ci_ui7.seed()  # the backend phases that send demo traffic need Prometheus/Loki/Grafana
    ci_phase3.run()  # SDK demo -> PostgreSQL
    ci_phase11.run()  # CLI: doctor (advanced tools are SKIP), init
    ci_ui0.run()
    ci_ui2.run()
    ci_ui3.run()
    ci_ui4.run()
    ci_ui5.run()
    ci_ui6.run()
    ci_guard.run()
    ci_notify.run()
    ci_map.run()
    ci_ui7.run("core")
    ci_b3.run()  # last: it stops PostgreSQL for a few seconds


def advanced() -> None:
    ci_phase1.run()
    ci_phase2.run()
    ci_phase3.run()
    ci_phase4.run()
    ci_phase5.run()
    ci_phase6.run()
    ci_phase7.run()
    ci_phase8.run()
    ci_phase9.run()
    ci_phase10.run()
    ci_phase11.run()
    ci_phase12.run()
    ci_phase13.run()
    ci_ui0.run()
    ci_ui2.run()
    ci_ui3.run()
    ci_ui4.run()
    ci_ui5.run()
    ci_ui6.run()
    ci_guard.run()
    ci_notify.run()
    ci_map.run()
    ci_ui7.run("advanced")
    ci_b3.run()  # last: it stops PostgreSQL for a few seconds


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["core", "advanced"], default="advanced")
    mode = parser.parse_args().mode
    print(f"stack mode: {mode}")
    core() if mode == "core" else advanced()
    summary()


if __name__ == "__main__":
    main()
