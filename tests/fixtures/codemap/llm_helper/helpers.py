import anthropic
import httpx
import redis
from openai import OpenAI

import llmops_toolkit as lo

client = OpenAI()
cache = redis.Redis()


@lo.track_llm(provider="openai", model="gpt-4o-mini")
def answer(question: str) -> str:
    cached = cache.get(question)
    if cached:
        return cached
    reply = client.chat.completions.create(model="gpt-4o-mini", messages=[])
    return summarise(reply)


def summarise(text: str) -> str:
    return anthropic.Anthropic().messages.create(model="claude", messages=[], max_tokens=10)


def fetch_page() -> str:
    return httpx.get("https://example.com").text
