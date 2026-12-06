# AI agent handoff — moneta-engine

## Identity

| Field | Value |
| --- | --- |
| System | moneta-engine: confirm-before-register personal ledger API |
| Checkout | this repository |
| Plan | wave 1 plan in the Developer `.plans/personal-expenses-wave-1` notes (not part of this repo) |
| Pins | guardrails 1.19.1 `3d404035`, scaffold 1.18.0 `a9a98af`, pydevops 3.11.3 `8b0d7d08` |

## Delivery status

| Phase | State |
| --- | --- |
| P0 T1–T3 | Done. `main` is `22184a8` and is the default branch. |
| P0 T4 | moneta-web not started |
| P1 T1 | Contracts are on `feature-contracts` (`eec4aa7`). Pull request #2 targets `main` and is blocked on CI image access. |
| P1 schema | On `feature-schema`, based on `feature-contracts`. Alembic creates the 36 ledger tables, the deferred allocation-sum check, and the seed taxonomy. Local CI green. No HTTP server yet. |

## Commands

```bash
uv sync --frozen --all-packages --group dev
bash scripts/check-ci-local.sh
sh scripts/check-submodule-pins.sh
sh scripts/check-no-data-files.sh
```

CI: `.github/workflows/ci.yml` calls pydevops `python-quality.yml` at High, `typecheck_strict`, `uv_workspace`, with `test_compose_file: docker-compose.test.yml` and service `postgres`. Schema tests inside that job reach Postgres at `host.docker.internal:54329`. A host run uses `localhost:54329`.

```bash
docker compose -f docker-compose.test.yml up --wait --detach
uv run alembic upgrade head && uv run alembic check
```

## Layout

`contracts` (`moneta_contracts`), `ingest` (`moneta_ingest`), `classify` (`moneta_classify`), `api` (`moneta`). Dependency direction is api → classify and ingest → contracts. Contracts hold the typed payloads. The API package holds the SQLAlchemy models and Alembic revisions under `api/migrations`. Ingest and classify are still docstring modules. Do not register an imported line without an explicit confirmation. Regex length is checked in contracts; RE2 compilation belongs in classify.

## Known pitfalls

- `scripts/check-submodule-pins.sh` reads `HEAD:path`. Stage the gitlinks before the first commit, or the index fallback applies only when `HEAD` does not exist.
- Personal data files are rejected even when gitignored if they get force-added. The check reads `git ls-files`.
- The pydevops workflow is public, but `ghcr.io/pirlruc/ci-lint` and `ghcr.io/pirlruc/ci-python` are private. `GITHUB_TOKEN` in this repo cannot pull them, so GitHub CI fails at the image pull. Local CI does not use those images. Do not merge a red pull request. Access needs a package grant for this repo, or a `container_token` secret.
- Radon maintainability is per file and the floor is 40. Keep the rule walker split across `rules.py`, `rule_text.py`, and `rule_numbers.py`. Keep ledger models split across `accounts`, `statement`, `transactions`, `import_rows`, `allocations`, `rule_tables`, `runs`, and `reporting`.
- The allocation-sum trigger is deferred, so it fires at commit. A host pytest uses `localhost:54329`; the CI container uses `host.docker.internal:54329`.
- Ruff `D107` is ignored. Google style and pydoclint document `__init__` on the class.

## Suggested next work

1. Auth, after stating the session, CSRF, and password-hashing constraints in the same session. Then CRUD and the OpenAPI export.
2. Create `pirlruc/moneta-web` only after this engine's OpenAPI export exists, unless the web skeleton (P0 T4) is wanted first.

## Recent history

- `chore(scaffold): bootstrap the moneta-engine workspace` — pins, four members, data-file guard, CI caller. On `feature-bootstrap`.
- `main` is the default branch at the bootstrap commit. `feature-contracts` is pull request #2 and is not merged. `feature-schema` is not in a pull request yet, so its diff stays the schema commit after contracts lands.

*Last updated: 2026-12-06*
