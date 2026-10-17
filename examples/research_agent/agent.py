"""Research agent: an independent example service with NO web framework (plain asyncio script).

For each topic: plan -> search (calls the jobboard service over HTTP) -> summarize (streaming
LLM call). Each topic is one trace; with LLMOPS_PROPAGATE_HOSTS listing the jobboard host, the
jobboard's spans join that trace (one trace across two services).

Run: LLMOPS_SERVICE=research-agent JOBBOARD_URL=http://127.0.0.1:8001 \\
     python -m examples.research_agent.agent python rag
Prints `trace: <trace_id>` per topic.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import AsyncIterator

import httpx

import llmops_toolkit as lo

JOBBOARD = os.getenv("JOBBOARD_URL", "http://127.0.0.1:8001")
LLM_BASE = os.getenv("LLMOPS_DEMO_LLM_BASE_URL", "http://127.0.0.1:8089/v1")


@lo.track_llm(provider="fake", model="fake-model", prompt_version="summarize-v1")
async def summarize(prompt: str) -> AsyncIterator[dict]:
    body = {
        "model": "fake-model",
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    async with httpx.AsyncClient(timeout=10) as client:
        async with client.stream("POST", f"{LLM_BASE}/chat/completions", json=body) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    yield json.loads(line[6:])


async def research(topic: str, client: httpx.AsyncClient) -> str:
    with lo.span("research", attrs={"topic": topic}) as root:
        with lo.span("plan"):
            queries = [topic, f"{topic} engineer"]
        with lo.span("search"):
            found = (await client.get(f"{JOBBOARD}/jobs", params={"skill": topic})).json()
            if found:
                await client.get(f"{JOBBOARD}/jobs/{found[0]['id']}")
        text = []
        async for chunk in summarize(f"Summarize {len(found)} results for {queries}"):
            for choice in chunk.get("choices") or []:
                text.append(choice["delta"].get("content") or "")
        with lo.span("report", attrs={"chars": len("".join(text))}):
            pass  # e.g. write the report somewhere
        return root.trace_id


async def main(topics: list[str]) -> None:
    lo.init()  # everything from the environment
    async with httpx.AsyncClient(timeout=10) as client:
        for topic in topics:
            print(f"trace: {await research(topic, client)}", flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["python", "rag"]))
