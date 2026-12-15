# Stage 1: build the product UI (React, Vite). Stage 2: the Python server, serving that build at /.
FROM node:24.23.0-slim AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY llmops_toolkit ./llmops_toolkit
COPY llmops_server ./llmops_server
COPY llmops_cli ./llmops_cli
RUN pip install --no-cache-dir ".[server]"
COPY --from=ui /ui/dist /app/ui
ENV LLMOPS_UI_DIR=/app/ui
# Runs as an unprivileged user. Without LLMOPS_DB_URL the data goes to a SQLite file in /data (mount a
# volume there to keep it); set a PostgreSQL URL for anything long-lived, as the compose files do.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin llmops \
    && mkdir /data && chown llmops /data
ENV LLMOPS_DB_URL=sqlite:////data/llmops.db
VOLUME /data
WORKDIR /data
USER 10001
EXPOSE 8765
# 0.0.0.0 inside the container needs a password (LLMOPS_UI_PASSWORD_HASH from `llmops password --print`)
# or LLMOPS_ALLOW_REMOTE_UI=true (the compose files set it and publish the port on 127.0.0.1 only, or
# behind Caddy); otherwise serve.py refuses to start.
CMD ["python", "-m", "llmops_server.serve", "--host", "0.0.0.0", "--port", "8765"]
