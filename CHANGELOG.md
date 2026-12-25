# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- The image runs `worker`, `worker --check`, `db upgrade`, `db check`, `user create`, `user disable`, `user reset-password`, `migrate-legacy`, and `parity-report`. The README lists their exit codes. A password is read from standard input.

### Fixed

- Two uploads at the same time could leave the same line pending twice, or answer 500 for two copies of one file.
- A file name with accented letters or a semicolon was stored damaged.
- A NUL character in a text field returned 500. It returns 422 `invalid_body`.
- Every upload to the published image failed with 500. The parser process runs the entry script again, and that started a second server.
- A statement whose parsed result is larger than 64 KiB, about 300 lines, was reported as a timeout.

### Changed

- A file is parsed off the event loop, so other requests are answered meanwhile. One process takes four uploads and runs two parsers. Beyond that the answer is 503 `busy` with `Retry-After`.
- A parser process that cannot start answers 503 `parser_unavailable`.
- A file that was already imported is answered with 409 before it is parsed.
- A request body over 1 MiB is refused with 413, also when it declares no length. An imported rule file may be 4 MiB and a statement 10 MiB.
- The service no longer serves `/docs`, `/redoc`, or `/openapi.json`. The committed `openapi.json` describes the API.
- uvicorn writes no access log, because a search puts statement text in the query string. It no longer rewrites the client address from forwarded headers.
- A statement of more than 10 000 lines is refused with `too_large`.
- The image is built from Wolfi packages. It has no shell and no package manager, and the application files are read-only for the runtime user.
- A conversion fee, its stamp duty, and a refund copy the split of their purchase when both are in one file.
- A refund that found no purchase is proposed from the purchases of its merchant, and its confidence stays under the high band.
- The database has four new revisions. They add the columns of the pipeline and the worker, and the indexes of the lists, the history, and the inbox. A reverted file no longer holds its hash in the database. Run `moneta db upgrade` before the new application. A downgrade keeps every batch, and changes the stored hash of the extra batches of one file.
- `DATABASE_URL` has no default. A command that needs it and does not get it stops with status 3.
- `serve` and `worker` do not start on a database that is not at head.
- A worker claim is committed before the job runs, has a token, and lasts two minutes while it is renewed. A result is written only while the claim is still held. A lost database is tried again three times; any other failure makes the job dead at once.
- The worker logs one JSON line for each event, with the job id, its kind, a fixed code, and the class name of the error.
- A request for a job that already waits joins it, and keeps it from running until the request is committed.
- The nightly work runs once for each day at the first poll after 03:00 UTC. It deletes sessions a day after they end, done jobs after 30 days, dead jobs after 180, and previews after 180, and it counts the recent hits of each rule.
- A long apply commits every 500 lines.
- The model version includes the labels and amounts, so a line that is edited in place trains another model.
- `moneta_classify`: `LinkContext.settlement_merchant` is now `settlement_merchants`, and it takes registered `candidates`. `propose_settlements` takes a set of merchant keys. A proposal names the other end of its link.

### Fixed

- An apply whose job is dead no longer leaves its preview `applying`. The preview is `failed` and can be accepted again.
- A worker that is killed no longer retries the same job for ever, and one failed job no longer stops it or leaves a partial write.
- A command that was started without `DATABASE_URL` no longer uses a local database.
- The nightly work is no longer queued at every poll of 03:00, or missed when the worker is busy then.
- A model that cannot be fitted is no longer fitted again at every poll.
- A refund no longer has zero parts at full confidence.
- A split template with fixed parts larger than a small line no longer fails the whole import.
- A line no longer counts in its own history.
- A database password with `%` no longer breaks the migrations.
- An older model run can become the active one again.

### Security

- Every response has a content security policy, a referrer policy, a resource policy, and, with secure cookies, `Strict-Transport-Security`.
- An unexpected error answers 500 `internal_error`. The log has its type and the route, never its message. Database errors leave out their parameters.
- A text cell of the CSV export that a spreadsheet would run as a formula starts with an apostrophe. Amounts and dates are unchanged.
- The parser process writes nothing to the log, so a library message cannot quote the file. It also writes no core dump.
- The image scan needs no waiver. The packages behind eleven expired waivers are gone.
- `pillow` and `pypdfium2` are no longer installed. The engine did not use them.

## [0.1.0] - 2026-12-11

### Added

- Ledger HTTP API. An imported line stays staged until a person confirms it.
- Container image on GHCR. A `v*` tag publishes it. The process listens on port 8080 and does not register a line.
- OpenAPI document attached to the GitHub Release.
