"""`llmops eval run|compare`: run a YAML dataset, send scores, gate on regressions."""

from __future__ import annotations

from pathlib import Path

import typer

eval_app = typer.Typer(help="Run and compare evaluations (offline).", no_args_is_help=True)

EXIT_BAD_INPUT = 1
EXIT_DELIVERY_FAILED = 2
EXIT_REGRESSION = 3

THRESHOLD_HELP = "Max allowed drop of an evaluator mean (0..1) before the gate fails."


def _fail(message: str) -> typer.Exit:
    typer.secho(f"error: {message}", fg="red", err=True)
    return typer.Exit(EXIT_BAD_INPUT)


def _gate(base_path: Path, new_path: Path, threshold: float) -> bool:
    """Print the comparison; True when the gate passes."""
    from llmops_toolkit.eval import compare

    base, new = compare.load(base_path), compare.load(new_path)
    deltas = compare.compare(base, new, threshold)
    typer.echo(compare.to_markdown(base, new, deltas, threshold))
    return not any(d.regressed for d in deltas)


@eval_app.command("run")
def run_cmd(
    dataset: Path = typer.Argument(
        ..., help="Dataset YAML, e.g. evals/example/research_assistant.yaml"
    ),
    prompt_version: str = typer.Option(
        None, "--prompt-version", "-p", help="Overrides the dataset's."
    ),
    service: str = typer.Option(None, help="Service name for the scores (default: dataset, env)."),
    env: str = typer.Option(None, help="Environment label (default: LLMOPS_ENV)."),
    out: Path = typer.Option(Path(".llmops/evals"), help="Where JSON + markdown results go."),
    send: bool = typer.Option(True, "--send/--no-send", help="Send scores to LLMOPS_URL."),
    baseline: str = typer.Option(
        None, help="Gate against a baseline: results JSON path, run_id, or 'latest'."
    ),
    threshold: float = typer.Option(
        0.05, min=0.0, max=1.0, envvar="LLMOPS_EVAL_THRESHOLD", help=THRESHOLD_HELP
    ),
) -> None:
    """Run every case, score it, print a report.

    Exit 1 bad input, 2 scores not delivered, 3 regression versus --baseline.
    """
    import llmops_toolkit as lo
    from llmops_toolkit import _runtime
    from llmops_toolkit.eval import compare, report, runner
    from llmops_toolkit.eval import dataset as ds_mod

    try:
        ds = ds_mod.load(dataset)
        base_path = compare.find_baseline(baseline, out, ds.name) if baseline else None
    except (ds_mod.DatasetError, compare.CompareError) as exc:
        raise _fail(str(exc)) from exc

    init_kwargs: dict = {}
    if service or ds.service:  # otherwise LLMOPS_SERVICE (or the default) applies
        init_kwargs["service"] = service or ds.service
    if env:
        init_kwargs["env"] = env
    if not send:
        init_kwargs["url"] = ""
    lo.init(**init_kwargs)

    def progress(case: runner.CaseResult) -> None:
        marks = " ".join(f"{n}={'ok' if s.passed else 'FAIL'}" for n, s in case.scores.items())
        typer.echo(f"  {case.case_id}: {case.latency_s * 1000:.0f} ms  {marks}", err=True)

    typer.echo(
        f"running {ds.name}: {len(ds.cases)} cases x {len(ds.evaluators)} evaluators", err=True
    )
    try:
        result = runner.run(ds, prompt_version, on_case=progress)
    except ds_mod.DatasetError as exc:
        raise _fail(str(exc)) from exc

    rt = _runtime.get()
    _runtime.shutdown()  # flush scores before reporting delivery
    path = report.save(result, out)
    typer.echo(report.to_markdown(result))
    typer.echo(f"run_id: {result.run_id}")
    typer.echo(f"results: {path}")
    undelivered = (rt.transport.failed + rt.buffer.dropped) if rt is not None else 0
    if undelivered:
        typer.secho(
            f"warning: {undelivered} event(s) were not delivered to {rt.settings.url}; "
            "scores are only in the local results file",
            fg="yellow",
            err=True,
        )
    elif rt is not None:
        typer.echo(f"sent {rt.transport.sent} event(s) to {rt.settings.url}")
    if base_path is not None:
        try:
            passed = _gate(base_path, path, threshold)
        except compare.CompareError as exc:
            raise _fail(str(exc)) from exc
        if not passed:
            raise typer.Exit(EXIT_REGRESSION)  # the gate outranks a delivery problem
    if undelivered:
        raise typer.Exit(EXIT_DELIVERY_FAILED)


@eval_app.command("compare")
def compare_cmd(
    baseline: Path = typer.Argument(..., help="Baseline results JSON (.llmops/evals/...)."),
    candidate: Path = typer.Argument(..., help="Candidate results JSON."),
    threshold: float = typer.Option(
        0.05, min=0.0, max=1.0, envvar="LLMOPS_EVAL_THRESHOLD", help=THRESHOLD_HELP
    ),
) -> None:
    """Per-evaluator mean deltas. Exit 3 if any mean dropped more than --threshold."""
    from llmops_toolkit.eval import compare

    try:
        passed = _gate(baseline, candidate, threshold)
    except compare.CompareError as exc:
        raise _fail(str(exc)) from exc
    if not passed:
        raise typer.Exit(EXIT_REGRESSION)
