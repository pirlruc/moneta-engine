# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- The image runs `worker`, `worker --check`, `db upgrade`, `db check`, `user create`, `user disable`, `user reset-password`, `migrate-legacy`, and `parity-report`. The README lists their exit codes. A password is read from standard input.

### Changed

- The image is built from Wolfi packages. It has no shell and no package manager, and the application files are read-only for the runtime user.
- A conversion fee, its stamp duty, and a refund copy the split of their purchase when both are in one file.
- A refund that found no purchase is proposed from the purchases of its merchant, and its confidence stays under the high band.
- The database has four new revisions. They add the columns of the pipeline and the worker, and the indexes of the lists, the history, and the inbox. A reverted file no longer holds its hash in the database. Run `moneta db upgrade` before the new application. A downgrade keeps every batch, and changes the stored hash of the extra batches of one file.
- `DATABASE_URL` has no default. A command that needs it and does not get it stops with status 3.
- `serve` and `worker` do not start on a database that is not at head.
- A worker claim is committed before the job runs, has a token, and lasts two minutes while it is renewed. A result is written only while the claim is still held. A lost database is tried again three times; any other failure makes the job dead at once.
- A request for a job that already waits joins it, and keeps it from running until the request is committed.
- The nightly work runs once for each day at the first poll after 03:00 UTC. It deletes sessions a day after they end, done jobs after 30 days, dead jobs after 180, and previews after 180, and it counts the recent hits of each rule.
- A long apply commits every 500 lines.
- The model version includes the labels and amounts, so a line that is edited in place trains another model.
- `moneta_classify`: `LinkContext.settlement_merchant` is now `settlement_merchants`, and it takes registered `candidates`. `propose_settlements` takes a set of merchant keys. A proposal names the other end of its link.

### Fixed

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

- The image scan needs no waiver. The packages behind eleven expired waivers are gone.
- `pillow` and `pypdfium2` are no longer installed. The engine did not use them.

## [0.1.0] - 2026-12-11

### Added

- Ledger HTTP API. An imported line stays staged until a person confirms it.
- Container image on GHCR. A `v*` tag publishes it. The process listens on port 8080 and does not register a line.
- OpenAPI document attached to the GitHub Release.
