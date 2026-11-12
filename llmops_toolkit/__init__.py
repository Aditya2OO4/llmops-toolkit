"""llmops-toolkit SDK. Public API: init (more in later phases)."""

from __future__ import annotations

import logging
from importlib.metadata import PackageNotFoundError, version

from pydantic import ValidationError

from llmops_toolkit import _runtime
from llmops_toolkit.config import Settings

try:
    __version__ = version("llmops-toolkit")
except PackageNotFoundError:  # pragma: no cover
    __version__ = "0.0.0"

__all__ = [
    "__version__",
    "get_settings",
    "init",
    "instrument_celery",
    "instrument_fastapi",
    "span",
    "track_llm",
]

_log = logging.getLogger("llmops_toolkit")
_settings: Settings = Settings.model_construct()
_key_warned = False


def get_settings() -> Settings:
    return _settings


def _build_settings(values: dict[str, object]) -> Settings:
    """Settings from env + overrides. A field that fails validation falls back to its own default
    (with one warning); every valid field, including the API key and URL, is kept."""
    bad: list[str] = []
    for _ in range(len(Settings.model_fields)):
        try:
            settings = Settings(**values)  # type: ignore[arg-type]
        except ValidationError as exc:
            fields = {str(e["loc"][0]) for e in exc.errors() if e["loc"]} - set(bad)
            if not fields or not fields <= set(Settings.model_fields):
                raise
            for name in sorted(fields):  # an explicit default also wins over a bad env var
                values[name] = Settings.model_fields[name].get_default(call_default_factory=True)
            bad += sorted(fields)
            continue
        if bad:
            _log.warning("llmops: invalid value for %s; using the default", ", ".join(bad))
        return settings
    raise ValueError("settings did not validate")


def init(service: str | None = None, env: str | None = None, **overrides: object) -> Settings:
    """Configure the SDK. Never raises: an invalid field warns once and uses its default."""
    global _settings, _key_warned
    try:
        values = dict(overrides)
        if service is not None:
            values["service"] = service
        if env is not None:
            values["env"] = env
        _settings = _build_settings(values)
    except Exception as exc:  # noqa: BLE001 - FR1: must never raise
        try:
            _log.warning("llmops: invalid configuration (%s); using defaults", exc)
            _settings = Settings.model_construct()
        except Exception:  # noqa: BLE001
            pass
    try:
        if _settings.url and not _settings.api_key and not _key_warned:
            _key_warned = True
            _log.warning("llmops: LLMOPS_API_KEY is empty; the server will refuse every event")
    except Exception:  # noqa: BLE001 - FR1
        pass
    try:
        _runtime.start(_settings)
        logs.install(_settings)
        auto.start(_settings)
    except Exception:  # noqa: BLE001 - FR1
        pass
    return _settings


from llmops_toolkit.instrumentation import auto, logs  # noqa: E402
from llmops_toolkit.instrumentation.celery import instrument_celery  # noqa: E402
from llmops_toolkit.instrumentation.fastapi import instrument_fastapi  # noqa: E402
from llmops_toolkit.instrumentation.llm import track_llm  # noqa: E402
from llmops_toolkit.spans import span  # noqa: E402
