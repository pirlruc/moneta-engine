# moneta-engine

Self-hosted API for a personal expense ledger. It parses bank exports and card statements, proposes a category and a joint or personal attribution for each line, and stores a line only after a person confirms it.

Python 3.13 and PostgreSQL 18. This repository is the engine. The web UI is [moneta-web](https://github.com/pirlruc/moneta-web).

## Run the checks

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync --frozen --all-packages --group dev
docker compose -f docker-compose.test.yml up --wait --detach
uv run pytest
sh scripts/check-ci-local.sh
```

The workspace members are `moneta-contracts`, `moneta-ingest`, `moneta-classify`, and `moneta`.

## Image

`v0.1.0` publishes `ghcr.io/pirlruc/moneta-engine`. Pin the index digest. Platform digests are in the [v0.1.0 release](https://github.com/pirlruc/moneta-engine/releases/tag/v0.1.0). The process listens on port 8080. `GET /api/v1/health` does not touch the database. Startup still refuses empty secrets.

```bash
docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges \
  --tmpfs /tmp \
  -e DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/moneta \
  -e MONETA_SESSION_SECRET \
  -e MONETA_IDENTIFIER_KEY \
  -e MONETA_BIND_HOST=0.0.0.0 \
  -e MONETA_TRUSTED_PROXIES=172.20.0.5 \
  -p 127.0.0.1:8080:8080 \
  ghcr.io/pirlruc/moneta-engine@sha256:9ff48d8593f625529d4b85654b9049ba280490adc9b1ac9236efc56b85b95f73
```

`MONETA_SESSION_SECRET` and `MONETA_IDENTIFIER_KEY` are at least 32 bytes and are not stored in the image. The command is `moneta serve`. It does not register a line.

### Behind a proxy

Binding outside the loopback requires `MONETA_TRUSTED_PROXIES` and secure cookies (`MONETA_COOKIE_SECURE`, on by default). The list is separated by commas and takes addresses and networks. The engine reads `X-Forwarded-For` only from a connection that comes from a listed address, and takes the first address from the right that is not listed. That address is what the sign-in limits count.

- List every proxy between the client and the engine, each by its exact address. A whole Docker network would trust every container on it to name any client.
- A proxy on the same host is listed too, as `127.0.0.1`.
- With no list, the address of the connection is used, so every client behind a proxy shares one.
- `MONETA_TRUSTED_PROXY` was removed. The engine does not start while it is set.

### Sign-in limits

An address gets five attempts a minute. Five wrong passwords for one name from one address lock that pair for one minute, and each further one doubles the lock, up to 60 minutes. A refused attempt answers 429 with `Retry-After`. The counters are in memory, are forgotten 24 hours after the last failure, and are cleared by a restart. The log gets `signin_failures_high`, with a count and no name, when an hour holds 100 failures.

## Backup and restore

The ledger state is the Postgres database. The recovery point is 24 hours and the recovery time is 1 hour. The homelab backup unit runs `pg_dump -Fc --no-owner` as the database user and stores that custom-format dump with restic. It does not copy the Postgres data directory.

Restore the dump into an empty PostgreSQL 18 database:

```bash
pg_restore --no-owner --clean --if-exists --exit-on-error -d moneta moneta.dump
```

`moneta parity-report` reads a workbook and does not read this database. The published image command is `serve` and does not run that report. Restoring a dump does not register a line.

## What is stored

Uploaded files are not kept. Account identifiers are stored as a keyed hash plus the last four characters. Do not commit statements, workbooks, or exports. `scripts/check-no-data-files.sh` rejects those files outside `tests/fixtures/synthetic/`.

## Pins

Quality gates come from [pirlruc/guardrails](https://github.com/pirlruc/guardrails/tree/1.23.0) (`docs/guardrails`) and repository templates from [pirlruc/github-scaffold](https://github.com/pirlruc/github-scaffold/tree/1.23.0). CI calls [pydevops `python-quality.yml`](https://github.com/pirlruc/pydevops/blob/4.1.0/.github/workflows/python-quality.yml) at strictness High.
