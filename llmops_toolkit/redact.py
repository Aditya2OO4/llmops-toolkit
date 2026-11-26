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


_BUILTIN = [
    re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"),  # email address
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{8,}=*"),  # Authorization header value
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),  # JWT
    re.compile(
        r"\b(?:(?:sk|pk|rk)-[A-Za-z0-9_\-]{16,}|gh[pousr]_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}"
        r"|xox[abprs]-[A-Za-z0-9\-]{10,}|AIza[0-9A-Za-z_\-]{35})\b"
    ),  # common API key shapes (OpenAI/Anthropic, GitHub, AWS, Slack, Google)
]
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def _mask_card(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return MASK if 13 <= len(digits) <= 19 and _luhn(digits) else match.group(0)


def apply_builtin(text: str) -> str:
    """Mask emails, bearer tokens, JWTs, common API keys and card numbers (Luhn-valid only)."""
    for pattern in _BUILTIN:
        text = pattern.sub(MASK, text)
    return _CARD.sub(_mask_card, text)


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
