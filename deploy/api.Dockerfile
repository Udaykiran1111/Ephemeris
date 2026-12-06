# syntax=docker/dockerfile:1.7
# Ephemeris API / scheduler / monitors / migrate image (one image, four commands). Multi-arch:
#   docker buildx build --platform linux/arm64,linux/amd64 -f deploy/api.Dockerfile .
# Built from the repository root (the build context); see .dockerignore for what never enters the image.
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/app/models \
    SENTENCE_TRANSFORMERS_HOME=/app/models/sentence_transformers \
    EPHEMERIS_LOG_DIR=/app/logs

# WeasyPrint (PDF reports) needs Pango/HarfBuzz/fontconfig; no compiler: every dependency installs from a wheel
# (verified for linux/aarch64 and amd64, CPython 3.13).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 \
        libfontconfig1 fonts-liberation fonts-dejavu-core shared-mime-info \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# CPU-only torch: on amd64 PyPI's torch pulls ~3 GB of CUDA libraries; the CPU index has the same version without
# them. On arm64 PyPI's wheel is already CPU-only. Only wheels are accepted (no source builds).
RUN pip install --only-binary=:all: --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

# Embedding model for the assistant's curated-record retrieval, baked in at build time so the running containers
# never contact the Hugging Face Hub (HF_HUB_OFFLINE=1 below).
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

COPY backend/ backend/
COPY pipeline/ pipeline/
COPY ingestion/ ingestion/
COPY db/ db/
COPY deploy/*.py deploy/

# Curated incident corpus -> local Chroma store (no database needed), then drop root.
RUN HF_HUB_OFFLINE=1 python -m backend.seed_rag \
 && groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home-dir /app app \
 && mkdir -p /app/logs /app/state \
 && chown -R app:app /app/logs /app/state /app/chroma_data

ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
# One worker: sweep queue, screen slots, rate limits and the assistant cap are per process by design.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
