"""Stack acceptance checks. Each phase adds a module (ci_phaseN.py) and one line here."""

from __future__ import annotations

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
from ci_lib import summary


def main() -> None:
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
    summary()


if __name__ == "__main__":
    main()
