# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The image is built from Wolfi packages. It has no shell and no package manager, and the application files are read-only for the runtime user.
- A conversion fee, its stamp duty, and a refund copy the split of their purchase when both are in one file.
- A refund that found no purchase is proposed from the purchases of its merchant, and its confidence stays under the high band.
- The database has four new revisions. They add the columns of the pipeline and the worker, and the indexes of the lists, the history, and the inbox. A reverted file no longer holds its hash in the database. Run `alembic upgrade head` before the new application. A downgrade keeps every batch, and changes the stored hash of the extra batches of one file.
- `moneta_classify`: `LinkContext.settlement_merchant` is now `settlement_merchants`, and it takes registered `candidates`. `propose_settlements` takes a set of merchant keys. A proposal names the other end of its link.
- **Breaking:** confirming one row of a confirmation group also names every other pending member in `members`, as `row_id` and `proposal_hash`, or is refused with `group_incomplete`. A skip names every member in `row_ids`. A `proposal_changed` problem says which `row_id` changed.
- A registered line keeps the rule or model version that proposed it, and the foreign amount, currency, and rate. A batch records when it was finished.

### Fixed

- A refund no longer has zero parts at full confidence.
- A split template with fixed parts larger than a small line no longer fails the whole import.
- A line no longer counts in its own history.
- A database password with `%` no longer breaks the migrations.
- An older model run can become the active one again.
- A revert without `force` no longer refuses a line that nobody edited.
- Two requests can no longer both act on one inbox row, and a background refresh no longer writes over an edit, a confirm, or a revert.

### Security

- The image scan needs no waiver. The packages behind eleven expired waivers are gone.
- `pillow` and `pypdfium2` are no longer installed. The engine did not use them.

## [0.1.0] - 2026-12-11

### Added

- Ledger HTTP API. An imported line stays staged until a person confirms it.
- Container image on GHCR. A `v*` tag publishes it. The process listens on port 8080 and does not register a line.
- OpenAPI document attached to the GitHub Release.
