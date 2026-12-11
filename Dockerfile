# syntax=docker/dockerfile:1
# python:3.13-slim-bookworm

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3 AS build

COPY --from=ghcr.io/astral-sh/uv:0.9.17@sha256:5cb6b54d2bc3fe2eb9a8483db958a0b9eebf9edff68adedb369df8e7b98711a2 /uv /uv

WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY contracts contracts
COPY ingest ingest
COPY classify classify
COPY api api

ENV UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/src/.venv
RUN /uv sync --frozen --no-dev --all-packages --no-install-workspace --no-cache

FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3

LABEL org.opencontainers.image.title="moneta-engine" \
      org.opencontainers.image.description="HTTP API for a personal expense ledger. A line is stored only after a person confirms it." \
      org.opencontainers.image.source="https://github.com/pirlruc/moneta-engine" \
      org.opencontainers.image.url="https://github.com/pirlruc/moneta-engine" \
      org.opencontainers.image.documentation="https://github.com/pirlruc/moneta-engine/blob/main/README.md" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="0.1.0"

ARG REVISION=unknown
LABEL org.opencontainers.image.revision="${REVISION}"

COPY --chown=10001:10001 --from=build /src/.venv /opt/moneta/.venv
COPY --chown=10001:10001 contracts/src /opt/moneta/contracts/src
COPY --chown=10001:10001 ingest/src /opt/moneta/ingest/src
COPY --chown=10001:10001 classify/src /opt/moneta/classify/src
COPY --chown=10001:10001 api/src /opt/moneta/api/src
COPY --chown=10001:10001 api/migrations /opt/moneta/api/migrations
COPY --chown=10001:10001 docker/moneta /opt/moneta/bin/moneta

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/moneta/api/src:/opt/moneta/contracts/src:/opt/moneta/ingest/src:/opt/moneta/classify/src \
    PATH=/opt/moneta/bin:/opt/moneta/.venv/bin:/usr/local/bin:/usr/bin:/bin

RUN set -eu; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
      bsdutils=1:2.38.1-5+deb12u4 \
      libc6=2.36-9+deb12u15 \
      libc-bin=2.36-9+deb12u15 \
      libsmartcols1=2.38.1-5+deb12u4 \
      util-linux=2.38.1-5+deb12u4 \
      util-linux-extra=2.38.1-5+deb12u4 \
      mount=2.38.1-5+deb12u4 \
      libblkid1=2.38.1-5+deb12u4 \
      libmount1=2.38.1-5+deb12u4 \
      libuuid1=2.38.1-5+deb12u4 \
      libpam0g=1.5.2-6+deb12u3 \
      libpam-modules=1.5.2-6+deb12u3 \
      libpam-modules-bin=1.5.2-6+deb12u3 \
      libpam-runtime=1.5.2-6+deb12u3 \
      libzstd1=1.5.4+dfsg2-5+deb12u1 \
      zlib1g=1:1.2.13.dfsg-1+deb12u1; \
    rm -rf /var/lib/apt/lists/*; \
    find /opt/moneta/.venv -type d \( -name tests -o -name __pycache__ \) -prune -exec rm -rf {} +; \
    find / \( -path /proc -o -path /sys -o -path /dev \) -prune -o -type f -perm /6000 -exec chmod a-s {} +; \
    for path in /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.13 \
        /opt/moneta/.venv/bin/pip /opt/moneta/.venv/bin/pip3 /opt/moneta/.venv/bin/pip3.13; do \
      if [ -e "${path}" ]; then rm -f "${path}"; fi; \
    done; \
    rm -rf /usr/local/lib/python3.13/ensurepip /usr/local/lib/python3.13/site-packages; \
    chmod 755 /opt/moneta/bin/moneta

USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/v1/health', timeout=2)"]
ENTRYPOINT ["moneta"]
CMD ["serve"]
