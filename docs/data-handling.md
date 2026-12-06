# Data handling

Real statements, workbooks, and exports stay outside this repository.

- Ignore and reject `xls`, `xlsx`, `xlsb`, `csv`, `pdf`, `ofx`, `qif`, `sqlite`, `dump`, and `moneta-rules.json` unless the path is under `tests/fixtures/synthetic/`.
- A synthetic fixture of those types carries the marker `SYNTHETIC-FIXTURE`.
- Logs carry ids and counts. Parser errors carry row numbers, not cell text.
- Account identifiers are an HMAC plus the last four characters. The key is `MONETA_IDENTIFIER_KEY` and is never committed.
- Uploaded bytes are not retained.

`scripts/check-no-data-files.sh` runs in pre-commit and in `scripts/check-ci-local.sh`.
