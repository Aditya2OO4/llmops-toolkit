FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "fastapi>=0.110" "uvicorn>=0.29"
COPY examples/__init__.py ./examples/__init__.py
COPY examples/fake_llm ./examples/fake_llm
EXPOSE 8000
CMD ["uvicorn", "examples.fake_llm.app:app", "--host", "0.0.0.0", "--port", "8000"]
