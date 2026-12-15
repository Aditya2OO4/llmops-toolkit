"""A FastAPI app that answers questions with Claude (Anthropic), watched by llmops-toolkit.

    pip install llmops-toolkit anthropic fastapi uvicorn
    export ANTHROPIC_API_KEY=sk-ant-...
    export LLMOPS_API_KEY=...           # from the Setup screen of `llmops server`
    export LLMOPS_SERVICE=anthropic-app
    uvicorn examples.anthropic_app.app:app --port 8003
    curl -X POST localhost:8003/ask -H 'content-type: application/json' \
        -d '{"question": "What is RAG?"}'

Every request shows up on the screens; every Claude call with its tokens, cost and time on AI usage.
Costs come from a built-in price table; for a model it does not list yet, put the price in a file
named by LLMOPS_PRICING_FILE (same format as llmops_toolkit/data/prices.json), or the cost shows 0.
"""

from __future__ import annotations

import os

from anthropic import Anthropic
from fastapi import FastAPI
from pydantic import BaseModel

import llmops_toolkit as lo

lo.init()  # service name, server URL and key come from LLMOPS_* env vars
app = FastAPI(title="anthropic-app")
lo.instrument_fastapi(app)

client = Anthropic()
MODEL = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
SYSTEM = "Answer in two sentences, in plain words."


class Question(BaseModel):
    question: str


@lo.track_llm(provider="anthropic", model=MODEL, prompt_version="ask-v1")
def ask_llm(question: str):
    # Return the whole message: llmops reads the token counts from `message.usage`.
    return client.messages.create(
        model=MODEL,
        max_tokens=512,
        system=SYSTEM,
        messages=[{"role": "user", "content": question}],
    )


@app.post("/ask")
def ask(body: Question) -> dict[str, str]:
    message = ask_llm(body.question)
    return {"answer": "".join(b.text for b in message.content if b.type == "text")}
