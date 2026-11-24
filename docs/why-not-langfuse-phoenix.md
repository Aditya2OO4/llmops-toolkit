# Why does this exist, when Langfuse and Phoenix do?

Short answer: it is a learning-driven, lighter, self-hosted tool. It is **not** a replacement for
either of them. If you need what they offer, use them.

## What they are

- **[Langfuse](https://langfuse.com)** is a mature, open-source LLM engineering platform with a hosted
  option. Its self-hosted setup runs Postgres, Redis, ClickHouse and S3-compatible storage next to its
  web and worker containers ([docs](https://langfuse.com/docs/self-hosting)).
- **[Arize Phoenix](https://github.com/Arize-ai/phoenix)** is an open-source AI observability and
  evaluation tool. Its tracing is built on OpenTelemetry and OpenInference, and you can run it with
  `pip install arize-phoenix` and `phoenix serve` ([PyPI](https://pypi.org/project/arize-phoenix/)).

Both have far more integrations, more users, more features and a longer track record than this project.

## What is different here

- **Answers before data.** The screens start from four plain-word questions (is my app OK, what do I fix
  first, where do time and money go, did my last change make answers better or worse) and a short list of
  findings from fixed rules, instead of a trace explorer you query yourself.
- **Small footprint.** One Python process and one database file (SQLite) is enough to try it; PostgreSQL
  when you keep it running. No Redis, ClickHouse or object storage. Phoenix is also a single pip install;
  the difference is the shape of the screens, not the install.
- **App map.** It draws the steps your app actually took, what started what, and where each step lives in
  your code, from the events the SDK already sends.
- **Eval regression gate as an exit code.** `llmops eval run --baseline latest` exits 3 when a score drops,
  so a CI job can fail on a worse prompt, and the same scores show on the Quality screen.
- **Own event format, no OpenTelemetry** ([why](why-not-otel.md)). That keeps the SDK tiny, and costs
  you the OTel ecosystem.

## What you give up

- Python only; no prompt management, datasets UI, annotation queues, or hosted offering.
- No login yet (keep it on 127.0.0.1), one server process, alpha quality.
- Far fewer integrations. Anything outside FastAPI, Celery, httpx, SQLAlchemy and Redis needs a `span(...)`.

## Why build it anyway

To learn how an LLM monitoring stack works end to end: SDK that never blocks the host app, ingest, storage,
rules, evals, UI. If it also fits a small Python team that wants a quick, plain-words view, good.
