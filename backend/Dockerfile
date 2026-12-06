# syntax=docker/dockerfile:1
FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/models/hf \
    TIKTOKEN_CACHE_DIR=/models/tiktoken \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends curl && rm -rf /var/lib/apt/lists/*

# CPU-only PyTorch first (avoids pulling multi-GB CUDA wheels), then the rest.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch
COPY requirements.txt .
RUN pip install -r requirements.txt

# tiktoken BPE files are needed at runtime (llmlingua itself loads cl100k_base): bake them in.
RUN mkdir -p /models/tiktoken /models/hf && \
    python -c "import tiktoken; [tiktoken.get_encoding(e) for e in ('cl100k_base', 'o200k_base')]"

# Optionally bake model weights into the image (otherwise they download on first start
# into the /models volume). docker compose build --build-arg PRELOAD_MODELS=true
ARG PRELOAD_MODELS=false
ARG LLMLINGUA_MODEL=microsoft/llmlingua-2-bert-base-multilingual-cased-meetingbank
ARG EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
RUN if [ "$PRELOAD_MODELS" = "true" ]; then \
      python -c "from huggingface_hub import snapshot_download as d; d('$LLMLINGUA_MODEL'); d('$EMBEDDING_MODEL')"; \
    fi

COPY . .
RUN useradd --create-home --uid 10001 app && chown -R app:app /app /models
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD curl -fsS http://localhost:8000/api/health || exit 1
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-1} --proxy-headers"]
