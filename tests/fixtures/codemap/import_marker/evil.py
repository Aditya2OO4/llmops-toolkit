"""Writes MARKER next to itself the moment it is imported. The code map must never import it."""

from pathlib import Path

Path(__file__).with_name("MARKER").write_text("this module was imported")


def handler():
    return "never runs"
