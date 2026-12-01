# Multi-agent Research Assistant -> Cloud Run.
# Root Dockerfile used by `gcloud run deploy --source .` (Cloud Build).
# (deployment/Dockerfile is the equivalent for a local `docker build -f`.)
FROM python:3.13-slim

# uv for fast, reproducible installs straight from uv.lock
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

# 1) Dependencies first (cached layer) — from the lockfile, no dev/eval tools, no project
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# 2) App code + the prebuilt FAISS index (corpus PDFs are NOT needed at runtime)
COPY src/ ./src/
COPY faiss_index/ ./faiss_index/

# Cloud Run routes traffic to $PORT (default 8080). Vertex/Gemini auth comes from
# the service's GCP identity (ADC). GOOGLE_* are deploy env vars; TAVILY_API_KEY and
# API_KEY come from Secret Manager via --set-secrets (see README).
ENV PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "uv run --no-sync python -m uvicorn src.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
