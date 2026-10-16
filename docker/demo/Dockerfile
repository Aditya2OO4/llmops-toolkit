FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY llmops_toolkit ./llmops_toolkit
COPY examples ./examples
RUN pip install --no-cache-dir ".[celery]"
CMD ["celery", "-A", "examples.demo_app.tasks", "worker", "--loglevel=INFO", "--concurrency=2"]
