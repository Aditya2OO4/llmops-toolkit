"""Which libraries the code map recognises, by dotted name (docs/APP_MAP.md Part 2).

A call is matched on what it resolves to through the file's imports, never on a variable's name
alone: `client.chat.completions.create` counts only when `client` came from an AI library.
"""

from __future__ import annotations

import re

from llmops_toolkit.redact import MASK, apply_builtin, looks_like_token

# dotted prefix -> provider shown on the map
LLM_PROVIDERS = (
    ("openai", "openai"),
    ("anthropic", "anthropic"),
    ("litellm", "litellm"),
    ("langchain", "langchain"),  # also langchain_openai, langchain_core, langchain_anthropic...
    ("google.generativeai", "google"),
    ("google.genai", "google"),
    ("cohere", "cohere"),
    ("mistralai", "mistral"),
    ("ollama", "ollama"),
)
# the last name of a call that asks the model something (constructors and settings are not calls)
LLM_METHODS = frozenset(
    {
        "create", "stream", "parse", "generate_content", "generate_content_async", "completion",
        "acompletion", "text_completion", "embedding", "aembedding", "invoke", "ainvoke",
        "astream", "batch", "abatch", "chat", "generate", "embed", "complete", "rerank",
        "send_message", "count_tokens",
    }
)  # fmt: skip
LANGCHAIN_MODEL_NAMES = frozenset(
    {"OpenAI", "AzureOpenAI", "Anthropic", "Ollama", "init_chat_model", "init_embeddings"}
)
LANGCHAIN_MODEL_MODULES = frozenset({"chat_models", "llms", "embeddings"})
LANGCHAIN_NOT_MODELS = ("Template", "History", "Value", "Message", "Generation", "Result", "Chunk")
DATASTORES = (
    ("redis", "redis"),
    ("aioredis", "redis"),
    ("sqlalchemy", "sql"),
    ("sqlmodel", "sql"),
    ("psycopg", "postgres"),  # also psycopg2, psycopg_pool
    ("asyncpg", "postgres"),
    ("sqlite3", "sqlite"),
    ("aiosqlite", "sqlite"),
)
DATASTORE_LABELS = {
    "redis": "Redis",
    "sql": "SQL database (SQLAlchemy)",
    "postgres": "PostgreSQL",
    "sqlite": "SQLite",
    "s3": "Amazon S3",
}
HTTP_LIBRARIES = ("httpx", "requests", "aiohttp")
HTTP_METHODS = frozenset(
    {"get", "post", "put", "patch", "delete", "head", "options", "request", "send", "stream"}
)
ROUTER_CLASSES = frozenset(
    {
        "fastapi.FastAPI",
        "fastapi.APIRouter",
        "fastapi.applications.FastAPI",
        "fastapi.routing.APIRouter",
        "starlette.applications.Starlette",
        "starlette.routing.Router",
    }
)
APP_CLASSES = frozenset(
    {"fastapi.FastAPI", "fastapi.applications.FastAPI", "starlette.applications.Starlette"}
)
ROUTE_VERBS = frozenset({"get", "post", "put", "patch", "delete", "head", "options"})
ROUTE_ANY = frozenset({"api_route", "route"})  # methods=[...] (default GET)
CELERY_CLASSES = frozenset({"celery.Celery", "celery.app.Celery", "celery.app.base.Celery"})
SHARED_TASK = frozenset({"celery.shared_task", "celery.app.shared_task"})
ENQUEUE_METHODS = frozenset({"delay", "apply_async"})
TRACK_LLM = "track_llm"
MAX_DOC = 200
_WORD = re.compile(r"[A-Za-z0-9_\-:.=~]{20,}")


def _prefixed(dotted: str, prefix: str) -> bool:
    return dotted == prefix or dotted.startswith(prefix + ".") or dotted.startswith(prefix + "_")


def langchain_model(dotted: str) -> bool:
    """A LangChain object that asks a model: `ChatOpenAI`, `OllamaLLM`, `OpenAIEmbeddings`,
    `init_chat_model`, anything from a chat_models / llms / embeddings module. Prompts, parsers and
    retrievers also have `.invoke` but are not AI calls."""
    parts = dotted.split(".")
    name = parts[-1]
    return (
        (name.startswith("Chat") and not name.endswith(LANGCHAIN_NOT_MODELS))  # ChatPromptTemplate
        or name.endswith(("LLM", "Embeddings"))
        or name in LANGCHAIN_MODEL_NAMES
        or any(p in LANGCHAIN_MODEL_MODULES for p in parts[:-1])
    )


def llm_provider(dotted: str) -> str | None:
    for prefix, provider in LLM_PROVIDERS:
        if prefix == "langchain" and dotted.startswith(prefix):
            return provider if langchain_model(dotted) else None
        if _prefixed(dotted, prefix):
            return provider
    return None


def datastore(dotted: str, first_str: str | None = None) -> str | None:
    """The datastore kind of a dotted name. boto3 counts only for S3: `boto3.client("s3")`."""
    if dotted == "boto3" or dotted.startswith("boto3."):
        return "s3" if first_str == "s3" else None
    for prefix, kind in DATASTORES:
        if dotted.startswith(prefix):  # psycopg also covers psycopg2 and psycopg_pool
            return kind
    return None


def http_library(dotted: str) -> str | None:
    for lib in HTTP_LIBRARIES:
        if dotted == lib or dotted.startswith(lib + "."):
            return lib
    return None


def safe_doc(line: str | None) -> str | None:
    """The first docstring line as shown: at most 200 characters, keys and tokens masked."""
    if not line:
        return None
    text = apply_builtin(line)
    text = _WORD.sub(lambda m: MASK if looks_like_token(m.group(0)) else m.group(0), text)
    return text[:MAX_DOC].strip() or None
