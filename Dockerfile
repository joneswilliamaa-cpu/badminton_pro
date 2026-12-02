# syntax=docker/dockerfile:1.7
#
# Badminton AI Coach - production runtime image (coach dashboard, port 8502). APPLICATION ONLY.
#
# Build ONLY through the validated path, so the context is checked before Docker sees it:
#
#   python scripts/validate_docker_context.py --write-dockerignore    # runtime source closure
#   python scripts/validate_docker_context.py --write-manifest        # fails closed
#   docker build --build-arg VCS_REF=$(git rev-parse HEAD) -t badminton-ai-coach:<tag> .
#   docker save badminton-ai-coach:<tag> -o image.tar
#   python scripts/audit_docker_image.py --image-tar image.tar        # fails closed
#
# .dockerignore is deny-by-default and lists the runtime Python source file by file (the import
# closure of the entry points); config/docker_packaging_allowlist.json is the policy.
# No dataset, video, image, archive, feature cache or model checkpoint is copied into any stage.
#
# NO MODEL IS IN THIS IMAGE AND NONE MAY BE LOADED: no runtime model is PACKAGE_APPROVED
# (config/runtime_model_registry.json). The image therefore installs no model-inference package
# (requirements/runtime.lock.txt, not inference.lock.txt), runs in commercial_production mode, and
# the runtime model guard (packaging/runtime_guard, on PYTHONPATH) refuses any model file, model
# cache or local model server even if one is mounted. The dashboard reports that inference is
# unavailable. Release mode of the validator fails until the owner records packaging decisions.

# Exact patch release and content digest (Docker Hub, looked up 2026-11-11), the same CPython
# version as the project environment (.venv313, 3.13.14).
ARG PYTHON_IMAGE=python:3.13.14-slim-bookworm@sha256:67a1e1f215ccda113cfc024e8639049257e88f273898f595b61476d128d387e8

# ---------------------------------------------------------------- 1. dependencies
FROM ${PYTHON_IMAGE} AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
COPY requirements/runtime.lock.txt requirements/runtime.lock.txt
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-deps -r requirements/runtime.lock.txt \
 && /opt/venv/bin/pip check

# ---------------------------------------------------------------- 2. verify the staged tree
# The staged files must equal the packaging manifest the validator wrote: no extra file, none
# missing, same SHA-256. The validator script is standard-library only.
FROM ${PYTHON_IMAGE} AS verify
WORKDIR /stage
COPY . /stage
RUN python -I /stage/scripts/validate_docker_context.py --verify-staged /stage

# ---------------------------------------------------------------- 3. runtime
FROM ${PYTHON_IMAGE} AS runtime
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="Badminton AI Coach (application only)" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.base.name="python:3.13.14-slim-bookworm" \
      org.opencontainers.image.description="Coach dashboard without model weights; inference unavailable until models are PACKAGE_APPROVED" \
      org.opencontainers.image.licenses="NOASSERTION"
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin coach \
 && mkdir -p /data/uploads /app/outputs \
 && chown coach:coach /data/uploads /app/outputs
COPY --from=deps /opt/venv /opt/venv
COPY --from=verify --chown=coach:coach /stage /app
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/packaging/runtime_guard \
    BADMINTON_DEPLOYMENT_MODE=commercial_production \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    TORCH_FORCE_WEIGHTS_ONLY_LOAD=1 \
    COACH_DASHBOARD_PORT=8502
WORKDIR /app
USER coach
EXPOSE 8502
VOLUME ["/data/uploads", "/app/outputs"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8502/_stcore/health', timeout=4).status == 200 else 1)"]
# The container starts the MULTI-USER entry (secure_app.py), which shows nothing until the caller
# is identified. With no BADMINTON_AUTH_MODE set, every request gets the "closed" page: the image
# is fail-closed out of the box.
#
# 0.0.0.0 here is the address INSIDE the container, which the reverse proxy on the same private
# Docker network must be able to reach. It is not the public boundary: do not publish port 8502.
# Run it behind the proxy in deploy/secure/ (TLS, sign-in, the shared proxy secret).
CMD ["python", "scripts/streamlit_entry.py", "run", "streamlit_app/dashboard/secure_app.py", \
     "--server.address", "0.0.0.0", "--server.port", "8502", \
     "--server.enableXsrfProtection", "true", "--server.enableCORS", "true", \
     "--client.showErrorDetails", "false", "--client.toolbarMode", "minimal", \
     "--global.developmentMode", "false", \
     "--browser.gatherUsageStats", "false", \
     "--server.maxUploadSize", "2048", "--server.maxMessageSize", "2048"]
