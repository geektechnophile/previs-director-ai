# --- Stage 1: build the React Studio (frontend/) -------------------------
FROM node:22-alpine AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# --- Stage 2: Python runtime ----------------------------------------------
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PREVIS_DATA_DIR=/data/previs

WORKDIR /app

# ffmpeg is required for playable MP4 animatic export (media_ready stays
# honestly false without it); curl backs the container HEALTHCHECK.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ffmpeg \
    libgl1 \
    libegl1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir ".[geometry,export]"

# Opt-in local image-to-3D runtime: `docker build --build-arg INSTALL_IMAGE3D=true .`
ARG INSTALL_IMAGE3D=false
RUN if [ "$INSTALL_IMAGE3D" = "true" ]; then \
      pip install --no-cache-dir ".[image3d]" \
      && pip install --no-cache-dir "git+https://github.com/VAST-AI-Research/TripoSR.git@main"; \
    fi

COPY scripts ./scripts
COPY tests ./tests

# Built React Studio, served by FastAPI at /studio (assets at /studio-assets/).
COPY --from=frontend-build /build/dist ./src/previs/api/studio_dist

RUN mkdir -p /data/previs && useradd --create-home appuser && chown -R appuser:appuser /data /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --retries=5 --start-period=10s \
    CMD curl -fsS http://localhost:8000/healthz || exit 1

CMD ["uvicorn", "previs.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
