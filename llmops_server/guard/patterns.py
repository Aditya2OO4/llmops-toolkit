"""Text checks for GUARD-004/005. Plain regex and word lists: heuristics, never certainty."""

from __future__ import annotations

import math
import re

_SPACE = re.compile(r"\s+")
SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{36}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
_TOKEN = re.compile(r"[A-Za-z0-9+/_=-]{40,}")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")
_PHONE = re.compile(r"(?<![\w.])(?:\+\d[\d\s().-]{8,16}\d|\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4})(?!\d)")
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")


def normalize(text: str) -> str:
    return _SPACE.sub(" ", text.lower())


def mask(value: str) -> str:
    """First 4 characters and the length: the only form of a secret that is ever stored."""
    return f"{value[:4]}... ({len(value)} characters)"


def _entropy(token: str) -> float:
    counts = {c: token.count(c) for c in set(token)}
    return -sum(n / len(token) * math.log2(n / len(token)) for n in counts.values())


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def has_any(text: str, markers: list[str]) -> bool:
    low = normalize(text)
    return any(m.lower() in low for m in markers)


def secrets(text: str, min_entropy: float = 4.0) -> list[str]:
    found = [m.group(0) for p in SECRET_PATTERNS for m in p.finditer(text)]
    for m in _TOKEN.finditer(text):
        tok = m.group(0)
        has_mix = any(c.isdigit() for c in tok) and any(c.isalpha() for c in tok)
        if has_mix and _entropy(tok) >= min_entropy and not any(tok in f for f in found):
            found.append(tok)
    return found


def personal_data(text: str) -> list[str]:
    found = _EMAIL.findall(text) + _PHONE.findall(text)
    for m in _CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            found.append(m.group(0))
    return found
