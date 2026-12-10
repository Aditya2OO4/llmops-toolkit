# Releasing llmops-toolkit 0.1.0

The owner runs every step that publishes something: merging, making the repo public, pushing the tag and
uploading to PyPI. Nothing in the repo uploads to PyPI on its own. `release.yml` only builds, checks and attaches
the files to a GitHub Release when a `v*` tag is pushed.

Order matters: PyPI never lets you replace a file once it is uploaded, and the README images on PyPI load from
`raw.githubusercontent.com/.../main/`, so they show only after the repo is public and `main` has them.

## 1. Before you tag

1. **CI is green on the release branch.** Open GitHub, then Actions, and look at the last push to `release-finish`:
   - `ci`: `unit` (3.10 to 3.14), `package`, `two-servers` (3.12 and 3.14), `stack` (core, advanced), `cli`, `prod`
     are all green;
   - `ui`: all jobs green (the built UI in `llmops_server/static` matches a fresh build).
2. **The open decisions** in section 6 are answered (2026-12-09).
3. **Merge `release-finish` into `main`** with a pull request and wait for `ci` and `ui` to go green on `main`.
   The `pages` job redeploys the demo from `main`; open https://aditya2oo4.github.io/llmops-toolkit/ once.

## 2. Optional: a dry run on TestPyPI

Use this the first time, to see the README page and the install line work before the real upload.

```bash
python -m pip install build twine
python -m build                      # dist/llmops_toolkit-0.1.0.tar.gz and ...-py3-none-any.whl
twine check dist/*
twine upload --repository testpypi dist/*   # asks for a TestPyPI API token
```

Then, in a new empty folder with a new virtual environment:

```bash
python -m venv v && . v/bin/activate        # Windows: v\Scripts\activate
pip install --no-deps --index-url https://test.pypi.org/simple/ llmops-toolkit==0.1.0
pip install "llmops-toolkit[cli,server]==0.1.0"   # the dependencies from the real PyPI
llmops server                                 # open http://127.0.0.1:8765, the Setup screen shows
```

Two steps on purpose: TestPyPI holds broken placeholder uploads under some dependency names (on 2026-12-10 a
`fastapi` there failed with "No such file: DESCRIPTION.txt"), and a single install with `--extra-index-url`
picks them up.

TestPyPI keeps the version for good: a second TestPyPI dry run needs a new version number.

## 3. Make the repository public

Read decision D7 first: the commit author email in the history becomes public with the repo.
GitHub, then Settings, then General, then Danger Zone, then "Change visibility". Check that the README images
show on the GitHub page.

## 4. Tag the release

```bash
git switch main && git pull
git tag v0.1.0
git push origin v0.1.0
```

`release.yml` checks that the tag matches the version in `pyproject.toml`, builds the UI and the packages,
runs `twine check` and the clean-venv quick start against the wheel, and creates the GitHub Release `v0.1.0`
with both files attached. Wait for it to go green.

## 5. Upload to PyPI

Upload the two files the release job built and tested (download them from the GitHub Release into an empty
`dist/` folder), so PyPI gets exactly what CI checked:

```bash
twine check dist/*
twine upload dist/*        # asks for a PyPI API token (scope it to this project after the first upload)
```

Then check it the way a user would, in a new virtual environment:

```bash
pip install "llmops-toolkit[cli,server]"    # the server and the CLI
llmops server                                # Setup screen at http://127.0.0.1:8765
pip install llmops-toolkit                   # the SDK alone, as an app would
```

If something is wrong after the upload: a file cannot be replaced. "Yank" the release on PyPI (it stays
installable for pinned users only), fix it, and release the next version number.

After the release: set the next version in `pyproject.toml` and add an empty CHANGELOG section for it on `main`,
and update `tests/test_release_version.py`, which pins the first release.

## 6. Open decisions (with a recommendation each)

**Answered 2026-12-09: the owner agreed to all eight** (DECISIONS.md). Nothing below changes how the wire format works.

| # | Decision | Recommendation |
|---|----------|----------------|
| D1 | B2 contract wording: EVENT_CONTRACT says the beacon key "is derived from the API key" and "60 events per visitor per minute"; UI_API says `beacon_key` is "null when the server has no API key". The code uses its own `LLMOPS_BEACON_KEY`, limits per IP prefix, and null means "beacon off". | **Approve** the proposed wording. It describes what the code already does, tested since B2; the docs are wrong today. |
| D2 | B3 contract wording: the optional `X-LLMOps-Batch` header, NUL removal, the token cap 10,000,000 and the retries cap 1,000,000, "a 429 means nothing from that request was stored". | **Approve.** All of it is built and tested; event shapes and names are unchanged; an SDK that never sends the header works as before. |
| D3 | F-023: accepting and echoing an incoming trace header stays ON by default (`LLMOPS_ACCEPT_TRACE_HEADER`, `LLMOPS_ECHO_TRACE_HEADER`). | **Keep on.** Following a request across your own services is documented behavior; turning it off silently breaks that. A public app can turn it off. |
| D4 | F-025: the Host check answers 421 to an unknown dotted host, so people who reach the server by their own DNS name must set `LLMOPS_ALLOWED_HOSTS` (or `LLMOPS_PUBLIC_URL`). | **Keep.** It blocks DNS-rebinding against a server with no login; the quickstart names the setting. |
| D5 | F-014: `instrument_fastapi` warns once when `LLMOPS_GUARD_SALT` is empty, also in local dev. | **Keep for 0.1.0.** One line at start-up; it can be limited to production later without any contract change. |
| D6 | Built-in masking of captured content is on by default (`LLMOPS_REDACT_BUILTIN`); a judge score can change when an email in the question is masked. | **Keep on.** Captured content is off by default anyway; when someone turns it on, not leaking emails and keys matters more than a slightly different score. |
| D7 | F-029: the commit author email is in about 120 commits and becomes public with the repo; tracked internal files (`AGENTS.md`, `CLAUDE.md`, `DECISIONS.md`, `PROGRESS.md`, `START_HERE.md`, `UI_TRACK_ADOPTION.md`, `.claude/`, `guard-track/`) are visible too. | **Email:** accept it for the history (a rewrite breaks every clone and PR link) and switch future commits to the GitHub no-reply address (GitHub, then Settings, then Emails). **Files:** keep them: README "How this was built" points at them, and no secret is in any of them (scanned in R1). Decide separately on the two "interview" lines in ARCHITECTURE.md Section 2. |
| D8 | `release.yml` marked the GitHub Release as a pre-release, but 0.1.0 is a final version. | **Done in R3:** the flag is removed, so `v0.1.0` shows as "Latest". Put `--prerelease` back in `release.yml` if you prefer the old behavior. |
