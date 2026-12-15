# Releasing llmops-toolkit

0.1.0 was released on 2026-12-10 with these steps. For the next release, `X.Y.Z` below is its version.

The owner decides every step that publishes something: pushing the tag and approving the PyPI upload. When a `v*`
tag is pushed, `release.yml` builds, checks and attaches the files to a GitHub Release, then waits for the owner to
approve the `pypi` environment before it uploads those same files with Trusted Publishing (since 2026-12-10;
0.1.0 itself was uploaded by hand, so PyPI shows no provenance for it).

Order matters: PyPI never lets you replace a file once it is uploaded. The README images on PyPI load from
`raw.githubusercontent.com/.../vX.Y.Z/` (release.yml writes those links), so they show only while the repo is public.

## 1. Before you tag

1. **The release commit on `main`:** in `pyproject.toml` change `X.Y.Z.dev0` to `X.Y.Z`; in `CHANGELOG.md` rename
   `## Unreleased` to `## X.Y.Z`; in `README.md` and `docs/quickstart.md` change the old version to `X.Y.Z`.
   `tests/test_release_version.py` fails if one of these is missed.
2. **CI is green on that commit:** `ci` (`unit` 3.10 to 3.14, `package`, `two-servers`, `stack`, `cli`, `prod`)
   and `ui` (all jobs, including the built UI in `llmops_server/static` matching a fresh build).

## 2. Optional: a dry run on TestPyPI

It was done for 0.1.0. Use it again when the packaging changes, to see the page and the install line work.

```bash
python -m pip install build twine
python -m build                      # dist/llmops_toolkit-X.Y.Z.tar.gz and ...-py3-none-any.whl
twine check dist/*
twine upload --repository testpypi dist/*   # asks for a TestPyPI API token
```

Then, in a new empty folder with a new virtual environment:

```bash
python -m venv v && . v/bin/activate        # Windows: v\Scripts\activate
pip install --no-deps --index-url https://test.pypi.org/simple/ llmops-toolkit==X.Y.Z
pip install "llmops-toolkit[cli,server]==X.Y.Z"   # the dependencies from the real PyPI
llmops server                                 # open http://127.0.0.1:8765, the Setup screen shows
```

Two steps on purpose: TestPyPI holds broken placeholder uploads under some dependency names (on 2026-12-10 a
`fastapi` there failed with "No such file: DESCRIPTION.txt"), and a single install with `--extra-index-url`
picks them up.

TestPyPI keeps the version for good: a second TestPyPI dry run needs a new version number.

## 3. The repository is public

Done on 2026-12-10 (decision D7: the commit author email in the history is public). Keep it public: the PyPI
page's images and links point at it.

## 4. Tag the release

```bash
git switch main && git pull
git tag vX.Y.Z
git push origin vX.Y.Z
```

`release.yml` checks that the tag matches the version in `pyproject.toml`, builds the UI and the packages,
runs `twine check` and the clean-venv quick start against the wheel, signs both files with Sigstore, and creates
the GitHub Release `vX.Y.Z` with the two files and their `.sigstore.json` signatures attached. Wait for it to go
green.

The same tag runs `image.yml`: it builds the server image for amd64 and arm64 and pushes
`ghcr.io/aditya2oo4/llmops-toolkit-server:X.Y.Z` and `:latest` with an SBOM and signed provenance. No approval step:
pushing the tag is the decision. **Once, after the first image is pushed:** GitHub, your profile, Packages,
`llmops-toolkit-server`, Package settings: set visibility to **Public** (new packages start private) and check that
it is linked to the repository.

## 5. Upload to PyPI: approve it

After the `release` job is green, the `publish` job waits with "Review deployments". Open the run (Actions, then
`release`), click **Review deployments**, tick `pypi`, **Approve and deploy**. It uploads the files the release job
built and checked, with provenance attestations; PyPI's "Security" tab then shows where they came from.

One-time setup (done 2026-12-10 unless noted):
- pypi.org, project `llmops-toolkit`, Settings, Publishing: GitHub publisher `Aditya2OO4/llmops-toolkit`,
  workflow `release.yml`, environment `pypi`.
- GitHub, Settings, Environments, `pypi`: **Required reviewers** = the owner; **Deployment branches and tags** =
  tags matching `v*`. Without the reviewer rule the upload starts without asking.
- Delete the PyPI API token used for 0.1.0 (pypi.org, Account settings, API tokens): nothing needs it now.

Fallback if Trusted Publishing is down: download the two files from the GitHub Release into an empty `dist/` and
run `twine check dist/*` then `twine upload dist/*` with a project-scoped API token.

Then check it the way a user would, in a new virtual environment:

```bash
pip install "llmops-toolkit[cli,server]"    # the server and the CLI
llmops server                                # Setup screen at http://127.0.0.1:8765
pip install llmops-toolkit                   # the SDK alone, as an app would
```

If something is wrong after the upload: a file cannot be replaced. "Yank" the release on PyPI (it stays
installable for pinned users only), fix it, and release the next version number.

After the release, on `main`: set `pyproject.toml` to the next `.dev0` version (e.g. `X.Y.(Z+1).dev0`) and add
`## Unreleased` at the top of `CHANGELOG.md`. Done for 0.1.0 on 2026-12-10.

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
