# syntax=docker/dockerfile:1
# cgr.dev/chainguard/wolfi-base:latest
# Wolfi is a glibc distribution, so the compiled wheels work, and it fixes its packages.

FROM cgr.dev/chainguard/wolfi-base:latest@sha256:0832f44406b8c9adac5783a829e2cae1daa7a7f32f56e61135f13151995385fc AS build

COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /usr/local/bin/uv

RUN apk add --no-cache python-3.13-base=3.13.18_git20261215-r0

# The runtime root holds only what Python and the wheels load. The package list stays, so a
# scanner sees every package.
RUN mkdir -p /rootfs/etc/apk /rootfs/tmp \
    && cp -a /etc/apk/repositories /etc/apk/keys /rootfs/etc/apk/ \
    && apk add --root=/rootfs --initdb --no-cache --no-scripts \
        python-3.13-base=3.13.18_git20261215-r0 \
        libstdc++=16.2.0-r5 \
    && rm -rf /rootfs/etc/apk/keys /rootfs/etc/apk/repositories /rootfs/var/cache/apk \
        /rootfs/usr/lib/python3.13/ensurepip /rootfs/usr/lib/python3.13/idlelib \
        /rootfs/usr/share/python-wheels \
    && printf 'root:x:0:0:root:/root:/sbin/nologin\nmoneta:x:10001:10001:moneta:/tmp:/sbin/nologin\n' \
        > /rootfs/etc/passwd \
    && printf 'root:x:0:\nmoneta:x:10001:\n' > /rootfs/etc/group \
    && chmod 1777 /rootfs/tmp

# Python links SQLite only for its sqlite3 module, which nothing here imports. SQLite has open
# advisories with no fixed package, so its files, the module, and the package record all go.
RUN find /rootfs -name '*sqlite*' -prune -exec rm -rf {} + \
    && awk 'BEGIN { RS = ""; ORS = "\n\n" } !/(^|\n)P:sqlite-libs(\n|$)/' \
        /rootfs/usr/lib/apk/db/installed > /tmp/installed \
    && mv /tmp/installed /rootfs/usr/lib/apk/db/installed

WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY contracts contracts
COPY ingest ingest
COPY classify classify
COPY api api

ENV UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/moneta/.venv \
    UV_PYTHON=/usr/bin/python3.13 \
    UV_PYTHON_DOWNLOADS=never
RUN uv sync --frozen --no-dev --all-packages --no-install-workspace --no-cache \
    && find /opt/moneta/.venv -type d \( -name tests -o -name __pycache__ \) -prune -exec rm -rf {} + \
    && find /rootfs /opt/moneta -type f -perm /6000 -exec chmod a-s {} +

FROM scratch

LABEL org.opencontainers.image.title="moneta-engine" \
      org.opencontainers.image.description="HTTP API for a personal expense ledger. A line is stored only after a person confirms it." \
      org.opencontainers.image.source="https://github.com/pirlruc/moneta-engine" \
      org.opencontainers.image.url="https://github.com/pirlruc/moneta-engine" \
      org.opencontainers.image.documentation="https://github.com/pirlruc/moneta-engine/blob/main/README.md" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="0.1.0"

ARG REVISION=unknown
LABEL org.opencontainers.image.revision="${REVISION}"

COPY --from=build /rootfs/ /
COPY --from=build /opt/moneta/.venv /opt/moneta/.venv
# Files stay owned by root, so the runtime user cannot change its own code.
COPY contracts/src /opt/moneta/contracts/src
COPY ingest/src /opt/moneta/ingest/src
COPY classify/src /opt/moneta/classify/src
COPY api/src /opt/moneta/api/src
COPY api/migrations /opt/moneta/api/migrations
COPY --chmod=755 docker/moneta /opt/moneta/bin/moneta

ENV LANG=C.UTF-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/opt/moneta/api/src:/opt/moneta/contracts/src:/opt/moneta/ingest/src:/opt/moneta/classify/src \
    PATH=/opt/moneta/bin:/opt/moneta/.venv/bin:/usr/bin:/bin

USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/v1/health', timeout=2)"]
ENTRYPOINT ["moneta"]
CMD ["serve"]
