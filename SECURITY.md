# Security policy

## Supported versions

llmops-toolkit is alpha. Security fixes go into the newest release on PyPI; older versions are not patched.

| Version | Supported |
|---|---|
| newest 0.x release | yes |
| older releases | no: please upgrade |

## Reporting a vulnerability

Please do **not** open a public issue for a security problem.

Report it privately on GitHub:
[report a vulnerability](https://github.com/Aditya2OO4/llmops-toolkit/security/advisories/new) (or open the
repository's **Security** tab and choose **Report a vulnerability**). Include what you found, how to reproduce it,
which version you used and what an attacker could do with it.

## What happens next

This is a project with one maintainer, so these are targets, not guarantees:

| Step | Within |
|---|---|
| First reply, confirming we received the report | 7 days |
| Assessment: is it a vulnerability, and how severe | 14 days |
| Fixed release for a confirmed vulnerability | 90 days, sooner for severe issues |

We agree a disclosure date with you. By default the advisory is published when the fixed version is on PyPI, and
at the latest 90 days after your report. If the issue is already public or being exploited, we release a fix and
disclose as soon as we can. Once a fix is released you will be credited in the advisory and the CHANGELOG, unless
you prefer not to be.

## Verifying a release

Releases are built by the GitHub release workflow. Each file on PyPI carries provenance (see "What has been
checked" below), and each GitHub Release also has a Sigstore signature (`.sigstore.json`) for every file. To check
a downloaded file:

```bash
pip install sigstore
python -m sigstore verify github llmops_toolkit-X.Y.Z-py3-none-any.whl \
  --cert-identity "https://github.com/Aditya2OO4/llmops-toolkit/.github/workflows/release.yml@refs/tags/vX.Y.Z"
```

## Things to know before you deploy

- **Without a password the screens have no sign-in.** Then they answer only the computer the server runs on: keep
  `llmops server` on 127.0.0.1 (the default). Run `llmops password` before the screens are reachable from a network;
  from then on everyone signs in. The production setup in [docs/prod-deploy.md](docs/prod-deploy.md) puts Caddy in
  front and exposes only the ingest paths.
- **The API key is a secret.** `llmops server` writes a random one to `.env` (git-ignored). Anyone with it can send
  data to your server.
- **The SDK never blocks or crashes your app**, but it sends what you track: do not pass secrets or personal data
  in span attributes or prompts you track unless you are allowed to store them.

## What has been checked

Before 0.1.0 the code had a release review and a security audit with a live attack run (static analysis, dependency
audits, a secret scan of the whole git history and a manual review of everything that faces the network). Findings
were fixed with tests or answered with a recorded decision:
[security audit, 2026-11-25](docs/security-audit-2026-11-25.md).

Releases from 0.1.1 on are uploaded to PyPI by the GitHub release workflow with Trusted Publishing, so each file on
PyPI carries provenance linking it to the commit and workflow that built it.
