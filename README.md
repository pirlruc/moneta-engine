# moneta-engine

Self-hosted API for a personal expense ledger. It parses bank exports and card statements, proposes a category and a joint or personal attribution for each line, and stores a line only after a person confirms it.

Python 3.13. PostgreSQL is the database once the ledger lands. This repository is the engine. The web UI is [moneta-web](https://github.com/pirlruc/moneta-web).

## Run the checks

Install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync --frozen --all-packages --group dev
uv run pytest
bash scripts/check-ci-local.sh
```

The HTTP service is not wired yet. The workspace members are `moneta-contracts`, `moneta-ingest`, `moneta-classify`, and `moneta`.

## What is stored

Uploaded files are not kept. Account identifiers are stored as a keyed hash plus the last four characters. Do not commit statements, workbooks, or exports. `scripts/check-no-data-files.sh` rejects those files outside `tests/fixtures/synthetic/`.

## Pins

Quality gates come from [pirlruc/guardrails](https://github.com/pirlruc/guardrails/tree/1.19.1) (`docs/guardrails`) and repository templates from [pirlruc/github-scaffold](https://github.com/pirlruc/github-scaffold/tree/1.18.0). CI calls [pydevops `python-quality.yml`](https://github.com/pirlruc/pydevops/blob/3.11.3/.github/workflows/python-quality.yml) at strictness High.
