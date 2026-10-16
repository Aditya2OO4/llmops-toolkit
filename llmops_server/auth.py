"""Bearer API key check."""

from __future__ import annotations

import hmac


def check_api_key(header: str | None, expected: str) -> bool:
    if not expected or not header:
        return False
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(token.strip().encode(), expected.encode())
