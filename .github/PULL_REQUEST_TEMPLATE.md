## What and why

<!-- What does this change, and why? Link the issue: "Fixes #123". -->

## How it was tested

<!-- Tests added or changed, and what you ran locally. -->

## Checklist

- [ ] Tests cover the change (a bug fix has a test that fails without it)
- [ ] `ruff check . && ruff format --check .` and `pytest` pass
- [ ] If `ui/` changed: UI checks pass and `python scripts/ui_static.py build` was run
- [ ] A line under `## Unreleased` in CHANGELOG.md, if users will notice the change
- [ ] No change to a frozen contract (event format, metric names, UI API, public SDK API), or it was agreed in an issue
