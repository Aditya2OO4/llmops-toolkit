# Quickstart

Status: Phase 0 (skeleton). The stack and instrumentation arrive in later phases.

```bash
python -m venv .venv
pip install -e ".[dev,cli,server,eval]"
llmops version
```

```python
import llmops_toolkit as lo

lo.init(service="my-app", env="local")  # never raises; reads LLMOPS_* env vars
```

Copy `.env.example` to `.env` and adjust. All configuration is via `LLMOPS_*` env vars.
