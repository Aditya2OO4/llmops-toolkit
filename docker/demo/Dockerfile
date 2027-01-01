# Base images are pinned by digest and packages by hash (requirements/*.txt); Dependabot bumps both.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
WORKDIR /app
COPY requirements/demo.txt ./requirements.txt
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY pyproject.toml README.md ./
COPY llmops_toolkit ./llmops_toolkit
COPY examples ./examples
RUN pip install --no-cache-dir --no-deps . && pip check
CMD ["celery", "-A", "examples.demo_app.tasks", "worker", "--loglevel=INFO", "--concurrency=2"]
