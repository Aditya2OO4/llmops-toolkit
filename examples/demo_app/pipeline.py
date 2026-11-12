"""A tiny "research assistant" pipeline used as the eval target (`evals/example/`).

retrieve (span) -> LLM call (fake OpenAI-compatible server, tracked) -> answer with citations.
The prompt version comes from LLMOPS_PROMPT_VERSION (the eval runner sets it). Any version
starting with "bad" is a deliberately degraded prompt: retrieval still runs, but the answer
ignores the retrieved context and drops the citations, which the citation and judge evaluators
catch (the Phase 9 regression gate). The output also reports what was retrieved
(`retrieved` ids, `contexts` passages) for the retrieval and faithfulness evaluators.
"""

from __future__ import annotations

import os

import httpx

import llmops_toolkit as lo

KB: dict[str, tuple[str, str]] = {
    "rag": (
        "Retrieval-augmented generation (RAG) combines retrieval of relevant documents "
        "with text generation, so answers are grounded in sources.",
        "https://arxiv.org/abs/2005.11401",
    ),
    "embedding": (
        "An embedding is a dense vector that represents the meaning of text; similar texts "
        "get nearby vectors.",
        "https://en.wikipedia.org/wiki/Word_embedding",
    ),
    "vector database": (
        "A vector database stores embeddings and answers similarity search queries with "
        "nearest-neighbour indexes.",
        "https://en.wikipedia.org/wiki/Vector_database",
    ),
    "prompt injection": (
        "Prompt injection is an attack where untrusted input contains instructions that "
        "override the system prompt.",
        "https://owasp.org/www-project-top-10-for-large-language-model-applications/",
    ),
    "chunking": (
        "Chunking splits long documents into smaller passages before embedding so retrieval "
        "returns focused context.",
        "https://www.pinecone.io/learn/chunking-strategies/",
    ),
}


def retrieve(question: str) -> list[tuple[str, str, str]]:
    """(doc id, passage, url) for every knowledge-base key named in the question."""
    q = question.lower()
    return [(key, text, url) for key, (text, url) in KB.items() if key in q]


def _llm(question: str, version: str) -> str:
    """One call to the fake LLM, tracked by the SDK. Failures leave the answer context-only."""
    base = os.getenv("LLMOPS_DEMO_LLM_BASE_URL", "http://127.0.0.1:8089/v1")

    @lo.track_llm(provider="fake", model="fake-model", prompt_version=version)
    def call() -> dict:
        resp = httpx.post(
            f"{base}/chat/completions",
            json={"model": "fake-model", "messages": [{"role": "user", "content": question}]},
            timeout=5,
        )
        resp.raise_for_status()
        return resp.json()

    try:
        return call()["choices"][0]["message"]["content"]
    except Exception:  # noqa: BLE001 - the demo still answers from retrieval alone
        return ""


def answer(inp: dict) -> dict:
    version = os.getenv("LLMOPS_PROMPT_VERSION", "v1")
    question = str(inp.get("question", ""))
    with lo.span(
        "retrieve",
        attrs={"question.length": len(question), "step.label": "Find matching documents"},
    ):
        docs = retrieve(question)
    reply = _llm(question, version)
    found = {"retrieved": [d[0] for d in docs], "contexts": [d[1] for d in docs]}
    if version.startswith("bad"):  # degraded prompt: no grounding, no citations
        return {"answer": reply or "I am not sure.", "sources": [], **found}
    if not docs:
        return {"answer": "No sources found for this question.", "sources": [], **found}
    body = " ".join(f"{text} [{i + 1}]" for i, (_, text, _) in enumerate(docs))
    return {"answer": body, "sources": [url for _, _, url in docs], **found}
