# PlantPulse v2 - Phase 8 - container image for the decision service (api/app.py).
# Build + run through docker-compose.yml (profile "container"), which adds the hardening that belongs to
# the RUN, not the image: read-only filesystem, no Linux capabilities, no-new-privileges, port on
# 127.0.0.1 only, and ONLY the 10 environment variables the API needs (never the whole .env).
# The image contains code and config only: no secrets (.dockerignore) and no model files - models/ is
# mounted read-only at run time, and the API verifies the signed manifest before loading anything.
FROM python:3.12-slim

# libgomp1: OpenMP runtime that LightGBM needs; nothing else is installed.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLCONFIGDIR=/tmp

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY plantpulse/ plantpulse/
COPY api/ api/
COPY config/plantpulse.yaml config/plantpulse.yaml

# Non-root user (uid 10001, no login shell, no home directory to write to).
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin ppapi
USER 10001

EXPOSE 8000
# slim images have no curl: use Python's own urllib
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

# 0.0.0.0 INSIDE the container is required for Docker's port forwarding; docker-compose.yml publishes
# it on 127.0.0.1:8000 only, so the API is still not reachable from the network.
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
