"""Stack acceptance checks. Each phase adds a module (ci_phaseN.py) and one line here."""

from __future__ import annotations

import ci_phase1
import ci_phase2
from ci_lib import summary


def main() -> None:
    ci_phase1.run()
    ci_phase2.run()
    summary()


if __name__ == "__main__":
    main()
