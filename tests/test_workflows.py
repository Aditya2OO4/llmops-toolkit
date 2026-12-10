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


def test_pages_deploy_retries_once():
    # deploy-pages sometimes lists no artifact right after the upload (ui runs #66 and #71).
    steps = yaml.safe_load((ROOT / ".github" / "workflows" / "ui.yml").read_text(encoding="utf-8"))
    steps = steps["jobs"]["pages"]["steps"]
    deploys = [s for s in steps if str(s.get("uses", "")).startswith("actions/deploy-pages")]
    assert len(deploys) == 2
    assert deploys[0].get("continue-on-error") is True
    assert deploys[1]["if"] == "steps.deployment.outcome == 'failure'"
