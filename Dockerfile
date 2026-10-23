# ==============================================================================
# Dockerfile — NoviSentra central server
# ==============================================================================
# dlib and opencv are the two packages that reliably break naive Dockerfiles:
#   - dlib needs cmake + a C++ compiler to build from source (no prebuilt
#     wheel for most Linux base images) — this alone is why a plain
#     `pip install -r requirements.txt` on a bare python:3.10-slim image
#     fails here specifically, not elsewhere.
#   - opencv (even opencv-python-headless) needs libgl1 and a few other
#     shared libraries present on the system, or it imports fine but
#     crashes the moment it touches actual image data.
# Both are handled explicitly below — this is the difference between a
# Dockerfile that builds and one that fails 20 minutes in in production.
# ==============================================================================

FROM python:3.10-slim AS builder

# Build-time system dependencies — cmake/g++ for dlib, nothing else needs
# to persist into the final image, hence the multi-stage build below.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    libopenblas-dev \
    liblapack-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .
COPY saas/requirements.txt saas-requirements.txt

# Installing into a virtualenv-like prefix so it can be copied wholesale
# into the slim final image, instead of carrying build tools into
# production.
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt \
    && pip install --no-cache-dir --prefix=/install -r saas-requirements.txt \
    && pip install --no-cache-dir --prefix=/install gunicorn

# ==============================================================================
FROM python:3.10-slim

# Runtime-only system dependencies — libgl1 for opencv, libglib for some
# of its transitive dependencies. No compiler toolchain in the final image.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local

WORKDIR /app
COPY . .

# Model cache and enrolled faces persist across container restarts via a
# named volume — see docker-compose.yml. Without this, every container
# restart re-triggers the ~5min face-encoding pass from scratch, exactly
# the startup problem that was already fixed once for local dev.
RUN mkdir -p /app/model_cache /app/src/data/enrolled_faces /app/src/snapshots

EXPOSE 5000

# Gunicorn, not the Flask dev server — the dev server's own startup
# banner literally warns against production use every single run.
# --workers 1: the camera pipelines run as background threads inside the
# process; multiple gunicorn workers would each try to open every camera
# independently, which is not what you want. --threads handles concurrent
# HTTP requests within that one worker instead.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "8", \
     "--timeout", "120", "flask_app:app"]
