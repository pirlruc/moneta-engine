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
| P0 T1–T3 | Workspace skeleton, data-file guard, High `python-quality` caller. Not pushed until the bootstrap commit. |
| P0 T4 | moneta-web not started |
| P1+ | Not started. Ledger still does not exist. No HTTP server. |

## Commands

```bash
uv sync --frozen --all-packages --group dev
bash scripts/check-ci-local.sh
sh scripts/check-submodule-pins.sh
sh scripts/check-no-data-files.sh
```

CI: `.github/workflows/ci.yml` calls pydevops `python-quality.yml` at High, `typecheck_strict`, `uv_workspace`. `test_compose_file` stays empty until the schema tests need Postgres.

## Layout

`contracts` (`moneta_contracts`), `ingest` (`moneta_ingest`), `classify` (`moneta_classify`), `api` (`moneta`). Dependency direction is api → classify and ingest → contracts. Members are docstring modules plus an import test. Fill them in plan order. Do not register an imported line without an explicit confirmation.

## Known pitfalls

- `scripts/check-submodule-pins.sh` reads `HEAD:path`. Stage the gitlinks before the first commit, or the index fallback applies only when `HEAD` does not exist.
- Personal data files are rejected even when gitignored if they get force-added. The check reads `git ls-files`.
- pydevops 3.11.3 is public. The caller does not pass `container_token`.

## Suggested next work

1. P1 contracts: money as integer minor units, bilingual labels, rule tree models.
2. P1 schema and Alembic, then auth (architect-critical spec first).
3. Create `pirlruc/moneta-web` only after this engine's OpenAPI export exists, unless the web skeleton (P0 T4) is wanted first.

## Recent history

- `chore(scaffold): bootstrap the moneta-engine workspace` — pins, four members, data-file guard, CI caller.

*Last updated: 2026-12-06*
