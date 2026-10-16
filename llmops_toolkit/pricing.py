"""Token price table (USD per 1M tokens). Built-in snapshot + optional LLMOPS_PRICING_FILE."""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("llmops_toolkit")
_BUILTIN = Path(__file__).parent / "data" / "prices.json"
_PER = 1_000_000
_table: dict[str, tuple[float, float]] | None = None
_warned: set[str] = set()


def _read(path: Path) -> dict[str, tuple[float, float]]:
    models = json.loads(path.read_text(encoding="utf-8"))["models"]
    return {k.lower(): (float(v["input"]), float(v["output"])) for k, v in models.items()}


def _load() -> dict[str, tuple[float, float]]:
    global _table
    if _table is None:
        table = _read(_BUILTIN)
        try:
            from llmops_toolkit import get_settings

            override = get_settings().pricing_file
            if override:
                table.update(_read(Path(override)))
        except Exception as exc:  # noqa: BLE001 - a bad override must not break the app
            log.warning("llmops: could not read pricing file (%s); using built-in prices", exc)
        _table = table
    return _table


def reset() -> None:
    """Forget the cached table (tests, or after changing LLMOPS_PRICING_FILE)."""
    global _table
    _table = None
    _warned.clear()


def price_for(provider: str, model: str) -> tuple[float, float] | None:
    """(input, output) USD per 1M tokens. Exact `provider/model`, then `model`, then prefix match.

    Prefix match lets "gpt-4o-mini-2024-07-18" use "gpt-4o-mini" and "llama-3.3-70b" use
    "llama-3.3-70b-versatile". The longest matching key wins.
    """
    table = _load()
    candidates = (f"{provider}/{model}".lower(), model.lower())
    for name in candidates:
        if name in table:
            return table[name]
    best: tuple[float, float] | None = None
    best_len = 0
    for key, price in table.items():
        short = key.split("/", 1)[-1]
        for name in candidates:
            for k in (key, short):
                if (name.startswith(k) or k.startswith(name)) and len(k) > best_len:
                    best, best_len = price, len(k)
    return best


def cost_usd(provider: str, model: str, input_tokens: int, output_tokens: int) -> float:
    price = price_for(provider, model)
    if price is None:
        key = f"{provider}/{model}"
        if key not in _warned:
            _warned.add(key)
            log.warning(
                "llmops: no price for %s; cost recorded as 0 (set LLMOPS_PRICING_FILE)", key
            )
        return 0.0
    return input_tokens * price[0] / _PER + output_tokens * price[1] / _PER
