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
  IMAGE
```

`IMAGE` is the digest of the release to run. These settings are those of the next release: the 0.1.0 image runs only `serve` and does not read `MONETA_TRUSTED_PROXIES`.

`MONETA_SESSION_SECRET` and `MONETA_IDENTIFIER_KEY` are at least 32 bytes and are not stored in the image. The command is `serve`, the default. It does not register a line.

### Behind a proxy

Binding outside the loopback requires `MONETA_TRUSTED_PROXIES` and secure cookies (`MONETA_COOKIE_SECURE`, on by default). The list is separated by commas and takes addresses and networks. The engine reads `X-Forwarded-For` only from a connection that comes from a listed address, and takes the first address from the right that is not listed. That address is what the sign-in limits count.

- List every proxy between the client and the engine, each by its exact address. A whole Docker network would trust every container on it to name any client.
- A proxy on the same host is listed too, as `127.0.0.1`.
- With no list, the address of the connection is used, so every client behind a proxy shares one.
- `MONETA_TRUSTED_PROXY` was removed. The engine does not start while it is set.

### Sign-in limits

An address gets five attempts a minute. Five wrong passwords for one name from one address lock that pair for one minute, and each further one doubles the lock, up to 60 minutes. A refused attempt answers 429 with `Retry-After`. The counters are in memory, are forgotten 24 hours after the last failure, and are cleared by a restart. The log gets `signin_failures_high`, with a count and no name, when an hour holds 100 failures.

## Commands

The image entry point is `moneta`, so a command follows the image name. `alembic.ini` is not in the image and is not needed. `v0.1.0` has only `serve`; the other commands ship in the next release.

| Command | Does | Needs |
|---|---|---|
| `serve` (default) | Listens on port 8080 | `DATABASE_URL`, both secrets, the bind and proxy settings |
| `worker` | Runs jobs until SIGTERM | `DATABASE_URL` |
| `worker --check` | Says whether the worker loop is alive | Nothing |
| `db upgrade` | Applies the pending migrations, one runner at a time | `DATABASE_URL` |
| `db check` | Says whether the database is at head | `DATABASE_URL` |
| `user create NAME` | Adds a person who can sign in | `DATABASE_URL`, a password on standard input |
| `user disable NAME` | Stops a sign-in and ends the sessions of that user | `DATABASE_URL` |
| `user reset-password NAME` | Replaces a password and ends the sessions of that user | `DATABASE_URL`, a password on standard input |
| `migrate-legacy WORKBOOK` | Previews a legacy workbook, or registers it with `--apply --user NAME` | `DATABASE_URL`, the workbook |
| `parity-report WORKBOOK` | Prints legacy and corrected monthly totals | The workbook only |
| `legacy-check WORKBOOK` | Counts the rows, codes, and matching monthly columns of a legacy workbook. Prints no description or amount | The workbook only |

`DATABASE_URL` has no default. `serve`, `worker`, `user`, and `migrate-legacy` do not run on a database that is not at head. `migrate-legacy` also takes `--cutoff YYYY-MM-DD`, `--member LABEL=NAME`, `--child CATEGORY` once for each child's category, `--show-names` to print the names that blocked a run, and `--dry-run`. A workbook is mounted into the container, read-only.

A password is one line of 12 to 200 characters that is not the username. Only the newline at its end is removed. On a terminal the command prompts and does not show what is typed. An argument is never read as a password.

```bash
docker run --rm -i --read-only --cap-drop ALL -e DATABASE_URL IMAGE user create ada < password.txt
docker run --rm -it -e DATABASE_URL IMAGE user reset-password ada
```

`user disable` refuses the last active user. No command enables a user again.

### Exit codes

| Code | Meaning | Commands |
|---|---|---|
| 0 | Done | All |
| 1 | Unexpected failure. For `worker --check`: the loop is not alive | All |
| 2 | Bad usage. For `migrate-legacy`, `parity-report`, and `legacy-check` also a workbook that cannot be read | All |
| 3 | A setting is missing or invalid, or `serve` refuses the configuration | All that need a setting |
| 4 | A named thing is missing or refused: a user, a password, a label of a workbook, or no user for `serve`. For `legacy-check`, a migration that would be refused | `serve`, `user`, `migrate-legacy`, `legacy-check` |
| 5 | The database is unavailable, another `db upgrade` kept the lock for 60 seconds, or a signal stopped the upgrade | All that need the database |
| 6 | Migrations are pending | `serve`, `worker`, `db check`, `user`, `migrate-legacy` |

### Worker

One worker runs for one database. It touches a file in `/tmp` after each round, and while a job runs for at most 15 minutes. `worker --check` exits 0 when that file is younger than 90 seconds. On SIGTERM it claims nothing more and gives the current job 20 seconds, so allow a stop grace period of 30 seconds. The image health check is the one of `serve`, so a worker container replaces it:

```yaml
worker:
  command: ["worker"]
  read_only: true
  tmpfs: [/tmp]
  stop_grace_period: 30s
  healthcheck:
    test: ["CMD", "moneta", "worker", "--check"]
    interval: 30s
    timeout: 10s
    start_period: 60s
    retries: 3
```

## Compose

`compose.yaml` starts the database, one `db upgrade` run, `serve` as `api`, and one `worker`. It needs only an image and a `.env` file.

```bash
cp .env.example .env    # then fill in the image and the three secrets
docker compose run --rm api user create ada     # starts the database and upgrades it first
docker compose up --wait
```

The API is published on `127.0.0.1:${MONETA_PORT:-8080}` and has no TLS of its own. Put a reverse proxy that ends TLS in front of it: the session cookie is `Secure`, so a browser does not keep it over plain HTTP. A proxy on the same host is trusted by default, because it arrives from the gateway of the `edge` network. A proxy elsewhere is named in `MONETA_TRUSTED_PROXIES`. The proxy must append the client address to `X-Forwarded-For`.

Start `serve` only after the first user exists: without one it stops with status 4 and is restarted. To upgrade, set `MONETA_IMAGE` to the new digest and run `docker compose up --wait`. Run other commands the same way as `user create`, for example `docker compose run --rm api db check`.

`sh scripts/smoke-compose.sh IMAGE` starts a throwaway copy, runs every command of the table above against it with synthetic data, and removes it.

## Backup and restore

The ledger state is the Postgres database. With `compose.yaml` it is in the `db-data` volume, and `docker compose exec -T db pg_dump -Fc --no-owner -U moneta moneta > moneta.dump` makes the dump. The recovery point is 24 hours and the recovery time is 1 hour. The homelab backup unit runs `pg_dump -Fc --no-owner` as the database user and stores that custom-format dump with restic. It does not copy the Postgres data directory.

Restore the dump into an empty PostgreSQL 18 database:

```bash
pg_restore --no-owner --clean --if-exists --exit-on-error -d moneta moneta.dump
```

`parity-report` reads a workbook and does not read this database. After a restore, `db check` says whether `db upgrade` is needed. Restoring a dump does not register a line.

## What is stored

Uploaded files are not kept. Account identifiers are stored as a keyed hash plus the last four characters. Do not commit statements, workbooks, or exports. `scripts/check-no-data-files.sh` rejects those files outside `tests/fixtures/synthetic/`.

## Pins

Quality gates come from [pirlruc/guardrails](https://github.com/pirlruc/guardrails/tree/1.23.0) (`docs/guardrails`) and repository templates from [pirlruc/github-scaffold](https://github.com/pirlruc/github-scaffold/tree/1.23.0). CI calls [pydevops `python-quality.yml`](https://github.com/pirlruc/pydevops/blob/4.1.0/.github/workflows/python-quality.yml) at strictness High.
