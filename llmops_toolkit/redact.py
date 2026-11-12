"""Keep secrets out of what the SDK sends: user patterns for text, a mask for URL tokens."""

from __future__ import annotations

import logging
import re

log = logging.getLogger("llmops_toolkit")
MASK = "[redacted]"
_TOKEN_CHARS = re.compile(r"^[A-Za-z0-9_\-:.=~]+$")


def compile_patterns(patterns: list[str]) -> list[re.Pattern[str]]:
    """Compile LLMOPS_REDACT_PATTERNS; a pattern that does not compile is skipped with a warning."""
    out: list[re.Pattern[str]] = []
    for pattern in patterns:
        try:
            out.append(re.compile(pattern))
        except re.error as exc:
            log.warning("llmops: ignoring invalid redact pattern %r (%s)", pattern, exc)
    return out


def apply(patterns: list[re.Pattern[str]], text: str) -> str:
    for pattern in patterns:
        text = pattern.sub(MASK, text)
    return text


def looks_like_token(segment: str) -> bool:
    """20+ characters of letters and digits (mixed) such as a bot token, API key or UUID."""
    return (
        len(segment) >= 20
        and bool(_TOKEN_CHARS.match(segment))
        and any(c.isdigit() for c in segment)
        and any(c.isalpha() for c in segment)
    )


def mask_path(path: str) -> str:
    """`/bot123456:AAH...secret/sendMessage` -> `/[redacted]/sendMessage` (names stay readable)."""
    return "/".join(MASK if looks_like_token(seg) else seg for seg in path.split("/"))
