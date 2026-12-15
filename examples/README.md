# Examples

Small apps that show how to connect your own code. Each one is a single file: two lines to set up
llmops-toolkit, plus `@lo.track_llm` on the function that calls the model.

| Example | What it shows | Run |
|---|---|---|
| [openai_app](openai_app/app.py) | FastAPI + the OpenAI SDK (or any OpenAI-compatible server: Groq, vLLM, ...) | `uvicorn examples.openai_app.app:app --port 8002` |
| [anthropic_app](anthropic_app/app.py) | FastAPI + the Anthropic SDK (Claude) | `uvicorn examples.anthropic_app.app:app --port 8003` |
| [langchain_app](langchain_app/app.py) | FastAPI + a LangChain chain (`prompt \| ChatOpenAI`) | `uvicorn examples.langchain_app.app:app --port 8004` |
| [jobboard](jobboard/app.py) | FastAPI + SQL + an LLM call over plain HTTP | see the file |
| [research_agent](research_agent/agent.py) | an agent with several steps and services | see the file |
| [demo_app](demo_app) | the app behind `llmops up --demo` (FastAPI, Celery, Redis, a fake LLM) | `llmops up --demo` |

Start a server first (`pip install "llmops-toolkit[cli,server]"`, then `llmops server`), copy the API key from
its Setup screen into `LLMOPS_API_KEY`, and run an example from the repository root. Each file's top comment has
the exact commands. The `@lo.track_llm` function returns the provider's whole response, so llmops can read the
token counts from it.
