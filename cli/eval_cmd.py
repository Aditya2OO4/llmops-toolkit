"""`llmops eval run`: run a YAML dataset, print the report, send scores to the server."""

from __future__ import annotations

from pathlib import Path

import typer

eval_app = typer.Typer(help="Run evaluations (offline).", no_args_is_help=True)

EXIT_DELIVERY_FAILED = 2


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
) -> None:
    """Run every case, score it, print a report. Exit 2 if scores could not be delivered."""
    import llmops_toolkit as lo
    from llmops_toolkit import _runtime
    from llmops_toolkit.eval import dataset as ds_mod
    from llmops_toolkit.eval import report, runner

    try:
        ds = ds_mod.load(dataset)
    except ds_mod.DatasetError as exc:
        typer.secho(f"error: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc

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
        typer.secho(f"error: {exc}", fg="red", err=True)
        raise typer.Exit(1) from exc

    rt = _runtime.get()
    _runtime.shutdown()  # flush scores before reporting delivery
    path = report.save(result, out)
    typer.echo(report.to_markdown(result))
    typer.echo(f"run_id: {result.run_id}")
    typer.echo(f"results: {path}")
    if rt is not None:
        failed = rt.transport.failed + rt.buffer.dropped
        if failed:
            typer.secho(
                f"warning: {failed} event(s) were not delivered to {rt.settings.url}; "
                "scores are only in the local results file",
                fg="yellow",
                err=True,
            )
            raise typer.Exit(EXIT_DELIVERY_FAILED)
        typer.echo(f"sent {rt.transport.sent} event(s) to {rt.settings.url}")
