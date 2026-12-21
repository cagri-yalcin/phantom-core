# syntax=docker/dockerfile:1

# Multi-stage so the runtime image carries no build tooling.
FROM python:3.13-slim AS builder

WORKDIR /build
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir --upgrade pip build \
 && python -m build --wheel --outdir /dist

FROM python:3.13-slim AS runtime

# A non-root user: the platform reads untrusted event files, so it has no
# business running as root (see SECURITY.md).
RUN useradd --create-home --shell /usr/sbin/nologin phantom

WORKDIR /app
# Pinned runtime dependencies first, then the wheel without resolving again:
# the image is built from exactly the versions the lock file was tested with.
COPY requirements/runtime.lock /tmp/runtime.lock
COPY --from=builder /dist/*.whl /tmp/
RUN python -m pip install --no-cache-dir -r /tmp/runtime.lock \
 && python -m pip install --no-cache-dir --no-deps /tmp/*.whl \
 && python -m pip check \
 && rm -f /tmp/*.whl /tmp/runtime.lock

COPY config/ ./config/
COPY data/samples/ ./data/samples/

RUN mkdir -p /data && chown -R phantom:phantom /app /data
USER phantom

ENV PHANTOM_CORE_DB=/data/phantom_core.db \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3).status == 200 else 1)"

ENTRYPOINT ["phantom-core"]
# Inside the container the API must listen on 0.0.0.0 to be reachable at all,
# which `serve` refuses without keys (ADR-13). docker-compose.yml publishes the
# port on the host's loopback only, so this is still a local service. Publishing
# it wider: replace --allow-unauthenticated with --auth and create keys with
# `docker compose exec api phantom-core --db /data/phantom_core.db keys create`.
CMD ["--db", "/data/phantom_core.db", "serve", "--host", "0.0.0.0", "--allow-unauthenticated"]
