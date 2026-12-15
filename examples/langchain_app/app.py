"""A FastAPI app with a LangChain chain (prompt | chat model), watched by llmops-toolkit.

    pip install llmops-toolkit langchain-openai fastapi uvicorn
    export OPENAI_API_KEY=sk-...
    export LLMOPS_API_KEY=...           # from the Setup screen of `llmops server`
    export LLMOPS_SERVICE=langchain-app
    uvicorn examples.langchain_app.app:app --port 8004
    curl -X POST localhost:8004/ask -H 'content-type: application/json' \
        -d '{"question": "What is RAG?"}'

Any LangChain chat model works the same way (ChatAnthropic, ChatGroq, ...): put @lo.track_llm on the
function that runs the chain and return the message, so llmops can read `usage_metadata`.
"""

from __future__ import annotations

import os

from fastapi import FastAPI
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

import llmops_toolkit as lo

lo.init()  # service name, server URL and key come from LLMOPS_* env vars
app = FastAPI(title="langchain-app")
lo.instrument_fastapi(app)

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
prompt = ChatPromptTemplate.from_messages(
    [("system", "Answer in two sentences, in plain words."), ("user", "{question}")]
)
chain = prompt | ChatOpenAI(model=MODEL)


class Question(BaseModel):
    question: str


@lo.track_llm(provider="openai", model=MODEL, prompt_version="ask-v1")
def ask_llm(question: str):
    return chain.invoke({"question": question})  # an AIMessage with usage_metadata


@app.post("/ask")
def ask(body: Question) -> dict[str, str]:
    return {"answer": str(ask_llm(body.question).content)}
