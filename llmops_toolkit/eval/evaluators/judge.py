"""LLM-as-judge evaluators: faithfulness, relevance (1-5 rubric -> value (x-1)/4).

The judge is any OpenAI-compatible chat endpoint, configured with LLMOPS_JUDGE_* env vars
(Groq by default; CI points it at the fake local LLM). Every score records the judge
provider/model, rubric version and prompt hash: in `Score.meta` (results JSON) and on a
`judge <evaluator>` span in the case's trace (Postgres `spans.attrs`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from llmops_toolkit.eval.evaluators.registry import Context, Score, evaluator
from llmops_toolkit.instrumentation.llm import track_llm
from llmops_toolkit.spans import span


class JudgeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LLMOPS_JUDGE_", extra="ignore")

    provider: str = "groq"
    base_url: str = "https://api.groq.com/openai/v1"
    model: str = "openai/gpt-oss-20b"  # Groq stopped serving the Llama models in 2026
    api_key: str = ""  # empty -> <PROVIDER>_API_KEY (e.g. GROQ_API_KEY)
    timeout_s: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=2, ge=0, le=5)  # on 429 / 5xx / connection errors


class JudgeError(RuntimeError):
    pass


SYSTEM = (
    "You are a strict evaluator. Score the answer with the rubric. Reply with JSON only: "
    '{"score": <integer 1-5>, "reason": "<one short sentence>"}'
)


@dataclass(frozen=True)
class Rubric:
    version: str
    template: str  # str.format fields: question, context, answer

    @property
    def prompt_hash(self) -> str:
        return hashlib.sha256((SYSTEM + "\n" + self.template).encode()).hexdigest()[:16]


RUBRICS: dict[str, Rubric] = {
    "faithfulness": Rubric(
        "1",
        "Rubric (faithfulness): is every claim in the answer supported by the context?\n"
        "5 = fully supported, 4 = minor unsupported detail, 3 = partly supported, "
        "2 = mostly unsupported, 1 = contradicts or ignores the context.\n\n"
        "<question>{question}</question>\n<context>{context}</context>\n"
        "<answer>{answer}</answer>",
    ),
    "relevance": Rubric(
        "1",
        "Rubric (relevance): does the answer address the question?\n"
        "5 = fully answers it, 4 = answers with minor gaps, 3 = partly, "
        "2 = barely related, 1 = off-topic or a non-answer.\n\n"
        "<question>{question}</question>\n<answer>{answer}</answer>",
    ),
}

_SCORE_RE = re.compile(r'"score"\s*:\s*"?([1-5])\b|\b([1-5])\b')


def parse_reply(text: str) -> tuple[int, str | None]:
    """(score 1-5, reason) from a JSON reply; falls back to the first digit 1-5."""
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            score = int(data.get("score"))
            if 1 <= score <= 5:
                reason = data.get("reason")
                return score, str(reason) if reason is not None else None
        except (ValueError, TypeError, AttributeError):
            pass
    found = _SCORE_RE.search(text)
    if not found:
        raise JudgeError(f"judge reply has no 1-5 score: {text[:200]!r}")
    return int(found.group(1) or found.group(2)), None


def _api_key(s: JudgeSettings) -> str:
    return s.api_key or os.getenv(f"{s.provider.upper()}_API_KEY", "")


_clients: dict[int, Any] = {}


def _client() -> Any:
    """One HTTP client per process: creating one costs ~13 ms CPU (TLS context), which online
    eval would otherwise burn per sample while the host app's request threads wait on the GIL."""
    import httpx

    pid = os.getpid()
    if pid not in _clients:
        _clients.clear()  # after fork(), never reuse the parent's connections
        _clients[pid] = httpx.Client()
    return _clients[pid]


def _post(s: JudgeSettings, body: dict[str, Any]) -> dict[str, Any]:
    import httpx

    headers = {"Authorization": f"Bearer {_api_key(s)}"} if _api_key(s) else {}
    url = s.base_url.rstrip("/") + "/chat/completions"
    for attempt in range(s.max_retries + 1):
        retry = attempt < s.max_retries
        try:
            resp = _client().post(url, json=body, headers=headers, timeout=s.timeout_s)
        except httpx.TransportError:
            if not retry:
                raise
            time.sleep(0.5 * 2**attempt)
            continue
        if retry and (resp.status_code == 429 or resp.status_code >= 500):
            wait = resp.headers.get("retry-after", "")
            time.sleep(min(float(wait), 10.0) if wait.isdigit() else 0.5 * 2**attempt)
            continue
        resp.raise_for_status()
        return resp.json()
    raise JudgeError("unreachable")  # pragma: no cover


def ask_judge(
    name: str, fields: dict[str, str], min_score: float = 4, settings: JudgeSettings | None = None
) -> Score:
    """Ask the judge to score `fields` with RUBRICS[name]; passed = score >= min_score."""
    s = settings or JudgeSettings()
    rubric = RUBRICS[name]
    meta = {
        "judge.provider": s.provider,
        "judge.model": s.model,
        "judge.rubric": name,
        "judge.rubric_version": rubric.version,
        "judge.prompt_hash": rubric.prompt_hash,
    }
    body = {
        "model": s.model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": rubric.template.format(**fields)},
        ],
    }
    tracked = track_llm(s.provider, s.model, f"judge-{name}-v{rubric.version}")(_post)
    with span(f"judge {name}", attrs=dict(meta)) as sp:
        reply = tracked(s, body)
        text = reply["choices"][0]["message"]["content"] or ""
        raw, reason = parse_reply(text)
        sp.set("judge.score", raw)
    return Score((raw - 1) / 4, raw >= min_score, reason, raw=float(raw), meta=meta)


def _judged(name: str, ctx: Context, fields: dict[str, str]) -> Score:
    return ask_judge(name, fields, float(ctx.setting("min_score", 4)))


@evaluator("faithfulness")
def faithfulness(ctx: Context) -> Score | None:
    contexts = ctx.contexts
    if not contexts:
        return None  # nothing to be faithful to
    return _judged(
        "faithfulness",
        ctx,
        {"question": ctx.question, "context": "\n\n".join(contexts), "answer": ctx.text},
    )


@evaluator("relevance")
def relevance(ctx: Context) -> Score | None:
    if not ctx.question:
        return None
    return _judged("relevance", ctx, {"question": ctx.question, "answer": ctx.text})
