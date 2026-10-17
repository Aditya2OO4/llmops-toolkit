"""Job board API: an independent example service (FastAPI + SQLite via SQLAlchemy + one LLM call).

Nothing llmops-specific is hard-coded: service name, env, URL and key come from LLMOPS_* env vars.
Run: LLMOPS_SERVICE=jobboard LLMOPS_API_KEY=... uvicorn examples.jobboard.app:app --port 8001

GET  /jobs?skill=python   search (SQL)
GET  /jobs/{job_id}       one job, 404 if unknown
POST /match {"resume": "..."}  asks the LLM which job fits best (prompt version match-v2)
"""

from __future__ import annotations

import os

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import llmops_toolkit as lo

lo.init()  # everything from the environment
app = FastAPI(title="jobboard")
lo.instrument_fastapi(app)

LLM_BASE = os.getenv("JOBBOARD_LLM_BASE_URL", os.getenv("LLMOPS_DEMO_LLM_BASE_URL", ""))
JOBS = [
    (1, "Backend engineer", "python fastapi postgres"),
    (2, "ML engineer", "python pytorch rag"),
    (3, "Data analyst", "sql dashboards"),
    (4, "Platform engineer", "kubernetes python observability"),
]

engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
with engine.begin() as conn:
    conn.execute(text("CREATE TABLE jobs (id INTEGER PRIMARY KEY, title TEXT, skills TEXT)"))
    conn.execute(
        text("INSERT INTO jobs VALUES (:id, :title, :skills)"),
        [{"id": i, "title": t, "skills": s} for i, t, s in JOBS],
    )


class Resume(BaseModel):
    resume: str


@lo.track_llm(provider="fake", model="fake-model", prompt_version="match-v2")
def rank(resume: str, titles: list[str]) -> dict:
    prompt = f"Which of these jobs fits best? {', '.join(titles)}. Resume: {resume}"
    resp = httpx.post(
        f"{LLM_BASE}/chat/completions",
        json={"model": "fake-model", "messages": [{"role": "user", "content": prompt}]},
        timeout=5,
    )
    resp.raise_for_status()
    return resp.json()


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/jobs")
def search(skill: str = "") -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, title FROM jobs WHERE skills LIKE :q ORDER BY id"),
            {"q": f"%{skill.lower()}%"},
        )
        return [{"id": r.id, "title": r.title} for r in rows]


@app.get("/jobs/{job_id}")
def get_job(job_id: int) -> dict:
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id, title, skills FROM jobs WHERE id = :id"), {"id": job_id}
        ).first()
    if row is None:
        raise HTTPException(404, "no such job")
    return {"id": row.id, "title": row.title, "skills": row.skills.split()}


@app.post("/match")
def match(body: Resume) -> dict:
    jobs = search(skill=body.resume.split()[0] if body.resume.split() else "")
    reply = rank(body.resume, [j["title"] for j in jobs])
    return {"candidates": jobs, "advice": reply["choices"][0]["message"]["content"]}
