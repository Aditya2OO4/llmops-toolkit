"""Bearer API key check."""

from __future__ import annotations

import hmac

MIN_KEY_LEN = 16
PLACEHOLDERS = ("change-me", "changeme", "your-key", "example", "secret", "password")


def weak_key(key: str) -> bool:
    """A key someone could guess: shorter than 16 characters or copied from an example file."""
    lowered = key.lower()
    return len(key) < MIN_KEY_LEN or any(p in lowered for p in PLACEHOLDERS)


def check_api_key(header: str | None, expected: str) -> bool:
    if not expected or not header:
        return False
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(token.strip().encode(), expected.encode())
