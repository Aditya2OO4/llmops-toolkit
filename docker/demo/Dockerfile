# Base images are pinned by digest and packages by hash (requirements/*.txt); Dependabot bumps both.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
COPY requirements/demo.txt ./requirements.txt
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY pyproject.toml README.md ./
COPY llmops_toolkit ./llmops_toolkit
COPY examples ./examples
RUN pip install --no-cache-dir --no-deps . && pip check
CMD ["celery", "-A", "examples.demo_app.tasks", "worker", "--loglevel=INFO", "--concurrency=2"]
