"""Quality screen: prompt versions and a before/after comparison of two of them (UI_API.md).

A version is represented by its latest test run (offline eval); a version that only has live
(online, sampled) scores is represented by its latest live run. Scores are shown 0-100.
"""

from __future__ import annotations

from sqlalchemy import Connection, func, select

from llmops_server.api_ui.models_quality import (
    CheckCompare,
    CompareSide,
    QualityCompare,
    QualityVersion,
    QualityVersions,
    WorseCase,
)
from llmops_server.insights.templates import check_label
from llmops_server.models import EvalRun, EvalScore, Span
from llmops_server.ui_view import epoch

SAME_WITHIN = 2.0  # points: a change this small is "Same"
WORSE_CASES = 20
KIND = {"offline": "test_run", "online": "live_sample"}


def _points(value: float) -> float:
    return round(value * 100, 1)


def _runs(conn: Connection, app: str) -> list[tuple[str, str, str, float, float, int]]:
    """[(version, mode, run_id, started_at, mean, cases)] of every scored run, newest first."""
    r, s = EvalRun.__table__.c, EvalScore.__table__.c
    stmt = (
        select(
            r.prompt_version,
            r.mode,
            r.run_id,
            r.started_at,
            func.avg(s.value),
            func.count(func.distinct(s.case_id)),
        )
        .join_from(EvalRun, EvalScore, r.run_id == s.run_id)
        .where(r.service == app)
        .group_by(r.prompt_version, r.mode, r.run_id, r.started_at)
        .order_by(r.started_at.desc())
    )
    rows = conn.execute(stmt)
    return [(v, m, rid, epoch(ts), float(mean), int(n)) for v, m, rid, ts, mean, n in rows]


def versions(conn: Connection, app: str) -> QualityVersions:
    picked: dict[str, QualityVersion] = {}
    counts: dict[tuple[str, str], int] = {}
    runs = _runs(conn, app)
    for version, mode, *_ in runs:
        counts[(version, mode)] = counts.get((version, mode), 0) + 1
    for version, mode, run_id, ts, mean, cases in runs:
        current = picked.get(version)
        if current is not None and (current.kind == "test_run" or mode != "offline"):
            continue  # a test run beats a live sample; within a kind the newest wins
        picked[version] = QualityVersion(
            version=version,
            kind=KIND.get(mode, "test_run"),
            run_id=run_id,
            runs=counts[(version, mode)],
            cases=cases,
            score=_points(mean),
            last_run_at=ts,
        )
    items = sorted(picked.values(), key=lambda v: v.last_run_at, reverse=True)
    return QualityVersions(app=app, items=items)


def _case_scores(conn: Connection, run_id: str) -> dict[tuple[str, str], tuple[float, str | None]]:
    s = EvalScore.__table__.c
    stmt = select(s.case_id, s.evaluator, s.value, s.trace_id).where(s.run_id == run_id)
    return {(c, e): (float(v), t) for c, e, v, t in conn.execute(stmt)}


def _content(conn: Connection, trace_ids: list[str]) -> dict[str, tuple[str, str]]:
    """{trace_id: (prompt, answer)} of the first AI call in each trace that captured content."""
    if not trace_ids:
        return {}
    c = Span.__table__.c
    stmt = (
        select(c.trace_id, c.attrs)
        .where(c.trace_id.in_(trace_ids), c.kind == "llm")
        .order_by(c.start_ts)
    )
    out: dict[str, tuple[str, str]] = {}
    for trace_id, attrs in conn.execute(stmt):
        attrs = attrs or {}
        if trace_id not in out and "llm.prompt" in attrs:
            out[trace_id] = (str(attrs["llm.prompt"]), str(attrs.get("llm.response", "")))
    return out


def _verdict(change: float) -> str:
    if abs(change) <= SAME_WITHIN:
        return "same"
    return "better" if change > 0 else "worse"


def compare(conn: Connection, app: str, a: str | None, b: str | None) -> QualityCompare | None:
    """Compare version a (before) with b (after). Defaults: b = newest, a = the one before it.

    None when a version has no scored run (or fewer than two versions exist for the defaults).
    """
    listed = {v.version: v for v in versions(conn, app).items}
    order = list(listed)
    if b is None:
        b = order[0] if order else None
    if a is None:
        rest = [v for v in order if v != b]
        a = rest[0] if rest else None
    if a not in listed or b not in listed or a == b:
        return None
    va, vb = listed[a], listed[b]
    cases_a, cases_b = _case_scores(conn, va.run_id), _case_scores(conn, vb.run_id)

    def means(cases: dict) -> dict[str, float]:
        acc: dict[str, list[float]] = {}
        for (_, evaluator), (value, _) in cases.items():
            acc.setdefault(evaluator, []).append(value)
        return {e: sum(v) / len(v) for e, v in acc.items()}

    mean_a, mean_b = means(cases_a), means(cases_b)
    checks = []
    for evaluator in sorted(set(mean_a) & set(mean_b)):
        pa, pb = _points(mean_a[evaluator]), _points(mean_b[evaluator])
        change = round(pb - pa, 1)
        checks.append(
            CheckCompare(
                evaluator=evaluator,
                label=check_label(evaluator),
                a=pa,
                b=pb,
                change=change,
                verdict=_verdict(change),
            )
        )
    drops = [
        (key, cases_a[key][0], value, trace_id)
        for key, (value, trace_id) in cases_b.items()
        if key in cases_a and _points(cases_a[key][0] - value) > SAME_WITHIN
    ]
    drops.sort(key=lambda d: (d[2] - d[1], d[0]))
    drops = drops[:WORSE_CASES]
    content = _content(conn, [t for *_, t in drops if t])
    worse = [
        WorseCase(
            case_id=case_id,
            evaluator=evaluator,
            a=_points(before),
            b=_points(after),
            input=content[trace_id][0] if trace_id in content else None,
            output=content[trace_id][1] if trace_id in content else None,
            trace_id=trace_id,
        )
        for (case_id, evaluator), before, after, trace_id in drops
    ]
    side = {
        v.version: CompareSide(version=v.version, run_id=v.run_id, cases=v.cases, kind=v.kind)
        for v in (va, vb)
    }
    return QualityCompare(a=side[a], b=side[b], checks=checks, worse_cases=worse)
