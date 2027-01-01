# Base images are pinned by digest and packages by hash (requirements/*.txt); Dependabot bumps both.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
WORKDIR /app
COPY requirements/fake-llm.txt ./requirements.txt
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY examples/__init__.py ./examples/__init__.py
COPY examples/fake_llm ./examples/fake_llm
EXPOSE 8000
CMD ["uvicorn", "examples.fake_llm.app:app", "--host", "0.0.0.0", "--port", "8000"]
