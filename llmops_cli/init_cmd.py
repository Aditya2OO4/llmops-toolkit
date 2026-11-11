"""`llmops init`: detect the frameworks a project uses and print the lines to add + env vars.

Read-only: scans dependency files and Python sources (skipping virtualenvs), writes nothing.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import typer

from llmops_cli import stack

SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", "site-packages", ".tox"}
MAX_FILES = 2000
DEP_FILES = ("requirements*.txt", "pyproject.toml", "setup.cfg", "setup.py", "Pipfile")
# package -> (import regex, provider for track_llm, example model)
LLM_SDKS = {
    "openai": (r"^\s*(from|import)\s+openai\b", "openai", "gpt-4o-mini"),
    "groq": (r"^\s*(from|import)\s+groq\b", "groq", "llama-3.3-70b-versatile"),
    "anthropic": (r"^\s*(from|import)\s+anthropic\b", "anthropic", "claude-3-5-haiku"),
    "gemini": (r"^\s*(from|import)\s+google\.(generativeai|genai)\b", "gemini", "gemini-2.0-flash"),
}
_FASTAPI_APP = re.compile(r"^(\w+)\s*(?::[^=]+)?=\s*FastAPI\(", re.M)
_CELERY_APP = re.compile(r"^(\w+)\s*(?::[^=]+)?=\s*Celery\(", re.M)
_SERVICE_OK = re.compile(r"[^a-z0-9._-]+")


@dataclass
class Detected:
    fastapi: list[tuple[Path, str]] = field(default_factory=list)  # (file, app variable)
    celery: list[tuple[Path, str]] = field(default_factory=list)
    llm: dict[str, Path] = field(default_factory=dict)  # sdk -> first file importing it
    deps: set[str] = field(default_factory=set)  # names found in dependency files


def _py_files(root: Path):
    count = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.endswith(".py"):
                count += 1
                if count > MAX_FILES:
                    return
                yield Path(dirpath) / name


def detect(root: Path) -> Detected:
    found = Detected()
    for pattern in DEP_FILES:
        for dep in root.glob(pattern):
            text = dep.read_text(encoding="utf-8", errors="ignore").lower()
            for name in ("fastapi", "celery", *LLM_SDKS, "google-generativeai", "google-genai"):
                if re.search(rf"(^|[\s\"'\[,]){re.escape(name)}\b", text, re.M):
                    found.deps.add("gemini" if name.startswith("google-") else name)
    for path in _py_files(root):
        text = path.read_text(encoding="utf-8", errors="ignore")
        rel = path.relative_to(root)
        found.fastapi += [(rel, m) for m in _FASTAPI_APP.findall(text)]
        found.celery += [(rel, m) for m in _CELERY_APP.findall(text)]
        for sdk, (pattern, _, _) in LLM_SDKS.items():
            if sdk not in found.llm and re.search(pattern, text, re.M):
                found.llm[sdk] = rel
    return found


def service_name(root: Path) -> str:
    name = _SERVICE_OK.sub("-", root.resolve().name.lower()).strip("-.")
    return (name or "my-service")[:64]


def snippet(found: Detected, service: str) -> list[str]:
    lines = ["import llmops_toolkit as lo", "", f'lo.init(service="{service}")']
    for path, var in found.fastapi[:1]:
        lines += [
            "",
            f"# {path.as_posix()}: after `{var} = FastAPI(...)`",
            f"lo.instrument_fastapi({var})",
        ]
    for path, var in found.celery[:1]:
        lines += [
            "",
            f"# {path.as_posix()}: after `{var} = Celery(...)`",
            f"lo.instrument_celery({var})",
        ]
    for sdk in sorted(set(found.llm) | (found.deps & set(LLM_SDKS))):
        _, provider, model = LLM_SDKS[sdk]
        lines += [
            "",
            f"# wrap the function that calls {sdk} (tokens, cost, latency, errors)",
            f'@lo.track_llm(provider="{provider}", model="{model}", prompt_version="v1")',
            "def ask(prompt: str): ...",
        ]
    return lines


def init(
    path: Path = typer.Argument(Path("."), help="Project to scan."),
    service: str = typer.Option(None, help="Service name (default: the folder name)."),
) -> None:
    """Detect FastAPI / Celery / LLM SDKs and print the lines to add plus the env vars."""
    stack.load_dotenv()
    root = path.resolve()
    if not root.is_dir():
        typer.secho(f"error: {path} is not a directory", fg="red", err=True)
        raise typer.Exit(1)
    found = detect(root)
    name = service or service_name(root)
    labels = (
        (["fastapi"] if found.fastapi or "fastapi" in found.deps else [])
        + (["celery"] if found.celery or "celery" in found.deps else [])
        + sorted(set(found.llm) | (found.deps & set(LLM_SDKS)))
    )
    typer.echo(f"detected: {', '.join(labels) or 'plain Python (no FastAPI/Celery/LLM SDK found)'}")
    if ("fastapi" in found.deps and not found.fastapi) or (
        "celery" in found.deps and not found.celery
    ):
        typer.echo(
            "note: a dependency is listed but no `app = FastAPI()` / `Celery()` line was found"
        )
    typer.echo("\n1. install\n")
    typer.echo("   pip install llmops-toolkit")
    typer.echo("\n2. add to your app (at startup)\n")
    typer.echo("\n".join(f"   {line}" if line else "" for line in snippet(found, name)))
    key = os.getenv("LLMOPS_API_KEY") or "<LLMOPS_API_KEY from the stack's .env>"
    typer.echo("\n3. environment\n")
    typer.echo(f"   LLMOPS_URL={os.getenv('LLMOPS_URL') or stack.urls()['server']}")
    typer.echo(f"   LLMOPS_API_KEY={key}")
    typer.echo("   LLMOPS_ENV=local")
    typer.echo("\n4. check: run the app, send a request, then `llmops doctor`")
