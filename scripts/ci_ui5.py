"""U5 stack checks: fake-LLM demo traffic across two models and two prompt versions, then AI usage
must equal the database (spend, calls, per model, per prompt version), the cost chart must add up
to the same spend, and it must carry a marker where prompt version v2 started."""

from __future__ import annotations

import httpx
from ci_lib import SERVER, check
from ci_phase6 import FAKE_LLM_PORT
from ci_ui0 import psql
from ci_ui3 import DemoApp, _once

APP, ENV = "demo", "u5"
TOLERANCE = 0.01
# (model, prompt version, calls), sent in this order
TRAFFIC = [
    ("fake-model", "v1", 8),
    ("fake-judge", "v1", 4),
    ("fake-judge", "v2", 6),
    ("fake-model", "v2", 2),
]


def _drive() -> str | None:
    llm = {"LLMOPS_DEMO_LLM_BASE_URL": f"http://127.0.0.1:{FAKE_LLM_PORT}/v1"}
    with DemoApp(ENV, **llm) as app:
        for model, version, n in TRAFFIC:
            for i in range(n):
                r = app.get(
                    "/llm",
                    params={"prompt": f"usage {i} words", "model": model, "version": version},
                )
                if r.status_code != 200:
                    return f"/llm {model} {version}: HTTP {r.status_code}"
    print(f"  sent {sum(n for *_, n in TRAFFIC)} AI requests: {TRAFFIC}")
    return None


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE * max(abs(b), 1e-12)


def _groups(by: str) -> dict[str, tuple[float, float]]:
    where = f"FROM llm_calls WHERE service='{APP}' AND env='{ENV}'"
    out = psql(f"SELECT {by}, count(*), sum(cost_usd) {where} GROUP BY {by}")
    return {k: (float(n), float(c)) for k, n, c in (line.split("|") for line in out.splitlines())}


def _matches() -> str | None:
    params = {"env": ENV, "range": "1h"}
    ai = httpx.get(f"{SERVER}/api/v1/apps/{APP}/ai", params=params, timeout=10).json()
    series = httpx.get(
        f"{SERVER}/api/v1/apps/{APP}/series", params={**params, "metric": "ai_cost_usd"}, timeout=10
    ).json()
    models, versions = _groups("model"), _groups("prompt_version")
    total_calls = sum(n for n, _ in models.values())
    total_cost = sum(c for _, c in models.values())
    bad = []
    pairs = [
        ("AI calls", ai["spend"]["calls"], total_calls),
        ("AI spend", ai["spend"]["cost_usd"], total_cost),
    ]
    pairs.append(("cost chart total", sum(v or 0 for _, v in series["points"]), total_cost))
    for kind, rows, db in (
        ("model", ai["by_model"], models),
        ("version", ai["by_prompt_version"], versions),
    ):
        screen = {g["name"]: (g["calls"], g["cost_usd"]) for g in rows}
        if set(screen) != set(db):
            bad.append(f"{kind}s on screen {sorted(screen)} vs database {sorted(db)}")
            continue
        for name, (n, c) in db.items():
            pairs += [
                (f"{kind} {name} calls", screen[name][0], n),
                (f"{kind} {name} cost", screen[name][1], c),
            ]
    bad += [f"{n}: screen={a:g} database={b:g}" for n, a, b in pairs if not _close(a, b)]
    labels = [m["label"] for m in series["markers"]]
    v2 = [
        m["ts"] for m in series["markers"] if m["label"] == "Prompt version v2 started being used"
    ]
    first_v2 = psql(
        "SELECT extract(epoch FROM date_trunc('minute', min(ts))) FROM llm_calls"
        f" WHERE service='{APP}' AND env='{ENV}' AND prompt_version='v2'"
    )
    if not v2 or not first_v2 or abs(v2[0] - float(first_v2)) > 1:
        bad.append(f"v2 marker {v2} is not at the first v2 call's minute ({first_v2})")
    if total_calls < sum(n for *_, n in TRAFFIC):
        bad.append(f"database has {total_calls:g} AI calls so far")
    if bad:
        return "; ".join(bad)
    for n, a, b in pairs:
        print(f"  {n:<26} screen={a:<12g} database={b:g}")
    print(f"  markers: {labels}")
    return None


def run() -> None:
    check("U5: demo AI traffic, 2 models x 2 versions", _once(_drive))
    check("U5: AI usage equals the database (1%)", _matches)
