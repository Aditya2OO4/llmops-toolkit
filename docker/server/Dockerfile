# Stage 1: build the product UI (React, Vite). Stage 2: the Python server, serving that build at /.
FROM node:20.18.0-slim AS ui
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
EXPOSE 8765
# 0.0.0.0 inside the container needs LLMOPS_ALLOW_REMOTE_UI=true (the compose files set it and
# publish the port on 127.0.0.1 only, or behind Caddy); otherwise serve.py refuses to start.
CMD ["python", "-m", "llmops_server.serve", "--host", "0.0.0.0", "--port", "8765"]
