"""A FastAPI app that answers questions with OpenAI, watched by llmops-toolkit.

    pip install llmops-toolkit openai fastapi uvicorn
    export OPENAI_API_KEY=sk-...        # and OPENAI_BASE_URL for a compatible server (Groq, vLLM)
    export LLMOPS_API_KEY=...           # from the Setup screen of `llmops server`
    export LLMOPS_SERVICE=openai-app
    uvicorn examples.openai_app.app:app --port 8002
    curl -X POST localhost:8002/ask -H 'content-type: application/json' \
        -d '{"question": "What is RAG?"}'

Every request shows up on the screens; every OpenAI call with its tokens, cost and time on AI usage.
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from openai import OpenAI
from pydantic import BaseModel

import llmops_toolkit as lo

lo.init()  # service name, server URL and key come from LLMOPS_* env vars
app = FastAPI(title="openai-app")
lo.instrument_fastapi(app)

client = OpenAI()
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
SYSTEM = "Answer in two sentences, in plain words."


class Question(BaseModel):
    question: str


@lo.track_llm(provider="openai", model=MODEL, prompt_version="ask-v1")
def ask_llm(question: str):
    # Return the whole response: llmops reads the token counts from `response.usage`.
    return client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}],
    )


@app.post("/ask")
def ask(body: Question) -> dict[str, str]:
    response = ask_llm(body.question)
    return {"answer": response.choices[0].message.content or ""}
