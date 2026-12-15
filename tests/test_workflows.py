"""GitHub workflow files load, and the release README rewrite really keeps the image path."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def test_every_workflow_is_valid_yaml_without_control_bytes():
    # 132e3fb shipped a raw \x01 byte in release.yml (a mangled sed \1): GitHub rejected the file.
    assert WORKFLOWS
    for path in WORKFLOWS:
        raw = path.read_bytes()
        bad = [b for b in raw if b < 32 and b not in (9, 10, 13)]
        assert not bad, f"{path.name} has control bytes {sorted(set(bad))}"
        assert isinstance(yaml.safe_load(raw), dict), path.name


def test_release_readme_rewrite_keeps_the_image_path():
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    line = next(x for x in release.splitlines() if "docs/img/" in x and "sed" in x)
    pattern, replacement = re.search(r"s#(.+?)#(.+?)#g", line).groups()
    # sed -E and Python agree on this pattern; sed's \1 is Python's \1 too.
    replacement = replacement.replace("${{ github.repository }}", "o/r").replace(
        "${{ github.ref_name }}", "v1"
    )
    out = re.sub(pattern, replacement, "![A](docs/img/a.png)")
    assert out == "![A](https://raw.githubusercontent.com/o/r/v1/docs/img/a.png)"


def test_prod_job_keeps_off_privileged_host_ports():
    # ci run #103: the runner already had 0.0.0.0:443 taken, so Caddy could not start.
    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    env = ci["jobs"]["prod"]["env"]
    assert int(env["LLMOPS_HTTP_PORT"]) > 1024 and int(env["LLMOPS_HTTPS_PORT"]) > 1024


def test_release_publishes_to_pypi_with_trusted_publishing():
    # The publisher registered on pypi.org names this workflow file and the `pypi` environment.
    path = ROOT / ".github" / "workflows" / "release.yml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    pub = wf["jobs"]["publish"]
    assert pub["needs"] == "release"
    assert pub["environment"]["name"] == "pypi"  # its required reviewer approves each upload
    assert pub["permissions"] == {"id-token": "write"}
    uses = [str(s.get("uses", "")) for s in pub["steps"]]
    assert any(u.startswith("pypa/gh-action-pypi-publish@") for u in uses)
    assert "password" not in str(pub)  # no token: Trusted Publishing only
    # The files PyPI gets are the ones the release job built and checked.
    upload = [s for s in wf["jobs"]["release"]["steps"] if "upload-artifact" in str(s.get("uses"))]
    assert upload and upload[0]["with"]["name"] == "dist"


def test_release_attaches_sigstore_signatures():
    # Scorecard's Signed-Releases check looks for signature files on the GitHub Release.
    path = ROOT / ".github" / "workflows" / "release.yml"
    job = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["release"]
    assert job["permissions"]["id-token"] == "write"
    names = [str(s.get("uses") or s.get("name")) for s in job["steps"]]
    action = "sigstore/gh-action-sigstore-python@"
    sign = next(i for i, n in enumerate(names) if n.startswith(action))
    upload = next(i for i, n in enumerate(names) if "upload-artifact" in n)
    create = next(i for i, n in enumerate(names) if n == "Create the GitHub Release")
    # After the dist artifact is saved (PyPI gets only the wheel and sdist), before the Release.
    assert upload < sign < create
    assert "dist/*" in job["steps"][create]["run"]


def test_server_image_is_pushed_only_from_a_tag():
    path = ROOT / ".github" / "workflows" / "image.yml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert wf[True]["push"] == {"tags": ["v*"]}  # YAML reads the key `on` as True
    steps = wf["jobs"]["image"]["steps"]
    pushing = [s for s in steps if "login-action" in str(s.get("uses")) or s.get("id") == "push"]
    assert pushing and all(s.get("if") == "github.event_name == 'push'" for s in pushing)
    push = next(s for s in steps if s.get("id") == "push")
    assert push["with"]["platforms"] == "linux/amd64,linux/arm64"
    assert push["with"]["sbom"] is True
    assert any("attest-build-provenance" in str(s.get("uses")) for s in steps)
    for step in steps:  # every action pinned to a commit
        if "uses" in step:
            assert len(step["uses"].split("@")[1]) == 40, step["uses"]


def test_server_image_runs_as_an_unprivileged_user():
    dockerfile = (ROOT / "docker" / "server" / "Dockerfile").read_text(encoding="utf-8")
    assert "\nUSER 10001\n" in dockerfile
    assert "VOLUME /data" in dockerfile


def test_scorecard_can_publish_the_badge():
    # scorecard.dev only accepts published results from a job with no `run:` steps, allowed actions
    # only, and no write permission beyond these two; read-all at the top level.
    path = ROOT / ".github" / "workflows" / "scorecard.yml"
    wf = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert wf["permissions"] == "read-all"
    job = wf["jobs"]["analysis"]
    assert job["permissions"] == {"security-events": "write", "id-token": "write"}
    allowed = ("actions/checkout@", "ossf/scorecard-action@", "github/codeql-action/upload-sarif@")
    for step in job["steps"]:
        assert "run" not in step
        assert str(step.get("uses", "")).startswith(allowed), step
    score = next(s for s in job["steps"] if s["uses"].startswith("ossf/scorecard-action@"))
    assert score["with"]["publish_results"] is True


def test_dependabot_branches_run_ci_once():
    # Each Dependabot branch has a PR; a push run on top doubled the queue (2026-12-11).
    for name in ("ci.yml", "ui.yml"):
        wf = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
        on = wf[True]  # PyYAML reads the bare key `on` as True
        assert on["push"]["branches-ignore"] == ["dependabot/**"], name
        assert "pull_request" in on, name


def test_every_action_is_pinned_to_a_commit():
    # A tag can be moved to other code; a commit SHA cannot (Scorecard "Pinned-Dependencies").
    # The `# vX.Y.Z` comment lets Dependabot bump SHA and comment together.
    pinned = re.compile(r"uses:\s*[\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+$")
    for path in WORKFLOWS:
        for line in path.read_text(encoding="utf-8").splitlines():
            if re.search(r"^\s*-?\s*uses:", line):
                assert pinned.search(line.strip()), f"{path.name}: {line.strip()}"


def test_pages_deploy_retries_once():
    # deploy-pages sometimes lists no artifact right after the upload (ui runs #66 and #71).
    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "ui.yml").read_text(encoding="utf-8"))
    steps = steps["jobs"]["pages"]["steps"]
    deploys = [s for s in steps if str(s.get("uses", "")).startswith("actions/deploy-pages")]
    assert len(deploys) == 2
    assert deploys[0].get("continue-on-error") is True
    assert deploys[1]["if"] == "steps.deployment.outcome == 'failure'"
