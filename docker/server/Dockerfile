FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY llmops_toolkit ./llmops_toolkit
COPY llmops_server ./llmops_server
COPY cli ./cli
RUN pip install --no-cache-dir ".[server]"
EXPOSE 8765
CMD ["uvicorn", "llmops_server.main:app", "--host", "0.0.0.0", "--port", "8765"]
