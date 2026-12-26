"""Regenerate the hash-locked files in requirements/ (CI and the Dockerfiles install only these).

Run from the repo root after changing a dependency in pyproject.toml or a requirements/*.in file:

    uv run --no-project python scripts/lock_requirements.py

Each file is resolved once for every Python from 3.10 up (`--universal`), so one lock serves the
whole CI matrix. Installs use `pip install --require-hashes -r requirements/<name>.txt`, then the
project itself with `pip install --no-deps`, then `pip check`, which fails if a lock misses
something pyproject.toml needs.
"""

from __future__ import annotations

import subprocess
import sys

EXTRAS = ["--extra", "dev", "--extra", "cli", "--extra", "server", "--extra", "eval"]
LOCKS: dict[str, list[str]] = {
    "dev": ["pyproject.toml", *EXTRAS],
    "server": ["pyproject.toml", "--extra", "server"],
    "demo": ["pyproject.toml", "--extra", "celery"],
    "fake-llm": ["requirements/fake-llm.in"],
    "tools": ["requirements/tools.in"],
}
COMPILE = ["uv", "pip", "compile", "--universal", "--generate-hashes", "--python-version", "3.10"]


def main() -> int:
    for name, inputs in LOCKS.items():
        cmd = [*COMPILE, "-q", *inputs, "--upgrade", "-o", f"requirements/{name}.txt"]
        print(" ".join(cmd))
        if subprocess.run(cmd).returncode != 0:
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
