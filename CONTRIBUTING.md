# Contributing to llmops-toolkit

Thanks for your interest! Bug reports, ideas and pull requests are all welcome.

## Before you start

- **Bugs and ideas:** open an [issue](https://github.com/Aditya2OO4/llmops-toolkit/issues) first, so we can agree on
  the problem before code is written. For small fixes (typos, docs) a pull request on its own is fine.
- **Security problems:** do not open a public issue. See [SECURITY.md](SECURITY.md).
- **Contracts are frozen:** the event format ([docs/EVENT_CONTRACT.md](docs/EVENT_CONTRACT.md)), the metric names
  ([docs/METRICS.md](docs/METRICS.md)), the UI API ([docs/UI_API.md](docs/UI_API.md)) and the public SDK API
  (`init`, `instrument_fastapi`, `instrument_celery`, `track_llm`, `span`) change only with a version bump. Please
  raise a change to any of them in an issue first.

## Set up

Python 3.10 or newer:

```bash
git clone https://github.com/Aditya2OO4/llmops-toolkit.git
cd llmops-toolkit
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev,cli,server,eval]"
```

The screens (`ui/`) need Node.js 22.12 or newer:

```bash
cd ui
npm ci
npm run dev:mock                 # the screens with made-up data, no server needed
```

## Check your change

```bash
ruff check . && ruff format --check .
pytest -ra
```

If you changed `ui/`:

```bash
cd ui
npm run typecheck && npm run lint && npm run lint:copy && npm test -- --run && npm run build
cd ..
python scripts/ui_static.py build    # refreshes the built screens committed in llmops_server/static
```

CI runs all of this, plus PostgreSQL stack checks and browser tests, on every pull request.

If you changed a dependency in `pyproject.toml`: CI and the Docker images install only from the hash-locked
files in `requirements/`, so refresh them with [uv](https://docs.astral.sh/uv/) and commit the result:

```bash
uv run --no-project python scripts/lock_requirements.py
```

## Pull requests

- One topic per pull request, with tests for what it changes. A bug fix comes with a test that fails without it.
- Keep the SDK safe for the host app: it must never raise into or block the app it runs in.
- No high-cardinality metric labels (no trace ids, user text or raw URL paths).
- Configuration only through environment variables.
- Add a line under `## Unreleased` in [CHANGELOG.md](CHANGELOG.md) if users will notice the change.
- Title in the form `fix: ...`, `feat: ...`, `docs: ...`, `ci: ...` or `chore: ...`; pull requests are squash-merged.

By contributing you agree that your work is released under the [MIT License](LICENSE) and that you follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
