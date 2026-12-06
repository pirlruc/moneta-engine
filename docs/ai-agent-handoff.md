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
| P0 T1–T3 | Done. Bootstrap is on `feature-bootstrap` (`22184a8`). |
| P0 T4 | moneta-web not started |
| P1 T1 | Contracts are on `feature-contracts`: money, labels, rule trees, templates, statements. Local CI green. No HTTP server and no schema yet. |

## Commands

```bash
uv sync --frozen --all-packages --group dev
bash scripts/check-ci-local.sh
sh scripts/check-submodule-pins.sh
sh scripts/check-no-data-files.sh
```

CI: `.github/workflows/ci.yml` calls pydevops `python-quality.yml` at High, `typecheck_strict`, `uv_workspace`. `test_compose_file` stays empty until the schema tests need Postgres.

## Layout

`contracts` (`moneta_contracts`), `ingest` (`moneta_ingest`), `classify` (`moneta_classify`), `api` (`moneta`). Dependency direction is api → classify and ingest → contracts. Contracts hold the typed payloads: integer minor units, bilingual labels, rule trees, split templates, and parsed lines. Ingest, classify, and api are still docstring modules. Do not register an imported line without an explicit confirmation. Regex length is checked here; RE2 compilation belongs in classify.

## Known pitfalls

- `scripts/check-submodule-pins.sh` reads `HEAD:path`. Stage the gitlinks before the first commit, or the index fallback applies only when `HEAD` does not exist.
- Personal data files are rejected even when gitignored if they get force-added. The check reads `git ls-files`.
- pydevops 3.11.3 is public. The caller does not pass `container_token`.
- Radon maintainability is per file and the floor is 40. Keep the rule walker split across `rules.py`, `rule_text.py`, and `rule_numbers.py`.
- Ruff `D107` is ignored. Google style and pydoclint document `__init__` on the class.

## Suggested next work

1. P1 schema and Alembic `0001`–`0004`, including the deferred allocation-sum check and `txn.confirmed_by`.
2. Auth, after an architect-critical spec. Then CRUD and the OpenAPI export.
3. Create `pirlruc/moneta-web` only after this engine's OpenAPI export exists, unless the web skeleton (P0 T4) is wanted first.

## Recent history

- `chore(scaffold): bootstrap the moneta-engine workspace` — pins, four members, data-file guard, CI caller. On `feature-bootstrap`.
- `feat(contracts): add money, label, and rule models` — on `feature-contracts`.

*Last updated: 2026-12-06*
