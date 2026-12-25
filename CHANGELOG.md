# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- Two uploads at the same time could leave the same line pending twice, or answer 500 for two copies of one file.
- A file name with accented letters or a semicolon was stored damaged.
- A NUL character in a text field returned 500. It returns 422 `invalid_body`.
- A sign-out while another request of the same session ran could answer 500.
- Every upload to the published image failed with 500. The parser process runs the entry script again, and that started a second server.
- A statement whose parsed result is larger than 64 KiB, about 300 lines, was reported as a timeout.

### Changed

- **Breaking:** `MONETA_TRUSTED_PROXY` is removed and startup refuses it. Set `MONETA_TRUSTED_PROXIES` to the addresses of the proxies. A bind outside the loopback needs that list and secure cookies.
- With `MONETA_COOKIE_SECURE=false` the cookies are `moneta_session` and `moneta_csrf`, because a browser drops a `__Host-` cookie that is not Secure.
- A file is parsed off the event loop, so other requests are answered meanwhile. One process takes four uploads and runs two parsers. Beyond that the answer is 503 `busy` with `Retry-After`.
- A parser process that cannot start answers 503 `parser_unavailable`.
- A file that was already imported is answered with 409 before it is parsed.
- A sign-in lock applies to one name from one address, so failures from elsewhere do not lock the owner out. Unknown names lock too. A failure is forgotten after 24 hours, and a 429 carries `Retry-After`.
- At most two passwords are hashed at once. When eight requests already hash or wait, sign-in and password change answer 503 `busy`.
- A session records when it was last used at most once in five minutes.
- A request body over 1 MiB is refused with 413, also when it declares no length. An imported rule file may be 4 MiB and a statement 10 MiB.
- The service no longer serves `/docs`, `/redoc`, or `/openapi.json`. The committed `openapi.json` describes the API.
- uvicorn writes no access log, because a search puts statement text in the query string. It no longer rewrites the client address from forwarded headers.
- A statement of more than 10 000 lines is refused with `too_large`.
- The image is built from Wolfi packages. It has no shell and no package manager, and the application files are read-only for the runtime user.
- A conversion fee, its stamp duty, and a refund copy the split of their purchase when both are in one file.
- A refund that found no purchase is proposed from the purchases of its merchant, and its confidence stays under the high band.
- The database has four new revisions. They add the columns of the pipeline and the worker, and the indexes of the lists, the history, and the inbox. A reverted file no longer holds its hash in the database. Run `alembic upgrade head` before the new application. A downgrade keeps every batch, and changes the stored hash of the extra batches of one file.
- `moneta_classify`: `LinkContext.settlement_merchant` is now `settlement_merchants`, and it takes registered `candidates`. `propose_settlements` takes a set of merchant keys. A proposal names the other end of its link.

### Fixed

- A refund no longer has zero parts at full confidence.
- A split template with fixed parts larger than a small line no longer fails the whole import.
- A line no longer counts in its own history.
- A database password with `%` no longer breaks the migrations.
- An older model run can become the active one again.

### Security

- A forwarded client address counts only from a listed proxy, read from the right. Before, a client behind the proxy setting could name any address.
- An unknown and a known name get the same sign-in answers in the same order. Before, only a known name could be locked, which told a stranger that it existed.
- A wrong current password counts against the sign-in limits, so a stolen session cannot guess the password without limit.
- A password change and the end of every session are one transaction, and a sign-in that overlaps it leaves no session.
- A stored password hash with old parameters is replaced at sign-in.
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
