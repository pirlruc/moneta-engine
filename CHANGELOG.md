# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- The image runs `worker`, `worker --check`, `db upgrade`, `db check`, `user create`, `user disable`, `user reset-password`, `migrate-legacy`, and `parity-report`. The README lists their exit codes. A password is read from standard input.
- `legacy-check WORKBOOK` counts what a legacy workbook holds and compares its monthly columns with what the rows add up to. It needs no database and prints no description or amount.
- `migrate-legacy` takes `--child CATEGORY` for each child's category, and `--show-names`.
- `compose.yaml` starts the database, one upgrade run, the API, and the worker. `scripts/smoke-compose.sh` runs every command against a built image.

### Fixed

- Two uploads at the same time could leave the same line pending twice, or answer 500 for two copies of one file.
- A file name with accented letters or a semicolon was stored damaged.
- A NUL character in a text field returned 500. It returns 422 `invalid_body`.
- A sign-out while another request of the same session ran could answer 500.
- Every upload to the published image failed with 500. The parser process runs the entry script again, and that started a second server.
- The bank export could not be imported: a line with no foreign amount holds dashes, which were read as a bad amount.
- Card statements could not be imported. The reader now follows the layout of the real statement: it takes the sign of each amount from the running balance, and refuses a file whose debt or cashback total does not match its rows.
- The legacy workbook gave no row: the reader now follows the sheets and columns of the real workbook, and a sheet that is present but gives no row is an error.
- The cashback of the old workbook is read as each programme writes it, and links to its purchase. Refunds in the cash and card sheets are kept, and a card line counts in the month of its value date.
- A statement whose parsed result is larger than 64 KiB, about 300 lines, was reported as a timeout.

### Changed

- `migrate-legacy` prints how many names blocked a run, and the names only with `--show-names`.
- The migration reads the database once and writes in batches, so a workbook of 11,000 rows is registered in seconds. Cash and card rows keep the scope and the label of their sheet.
- `parity-report` adds cash and card rows to the totals of their scope.
- The OpenAPI document declares the answers of the sign-in, probe, member, scope, and account routes, and the problem body with its list of codes. The answers are unchanged.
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
- **Breaking:** confirming one row of a confirmation group also names every other pending member in `members`, as `row_id` and `proposal_hash`, or is refused with `group_incomplete`. A skip names every member in `row_ids`. A `proposal_changed` problem says which `row_id` changed.
- A registered line keeps the rule or model version that proposed it, and the foreign amount, currency, and rate. A batch records when it was finished.
- A revert returns `unlinked_count` and `reopened_count`. A row of another file that was skipped as a duplicate of a removed line returns to the inbox, unless a person decided the skip.
- An import and a refresh build their proposals from the same input: confirmed history, split templates, the kind of the account, registered purchases, unsettled card statements, the debit names of card accounts, merchant aliases, and the high-confidence line of the active model. An import also queues a refresh of its batch.
- **Breaking:** a purchase and its conversion fees in one file form a confirmation group, so `group_id` is now set and a confirmation names every member.
- A proposal names the other end of a link in `link`, which the hash does not cover.
- A history or model proposal that names the personal scope of a member who does not own the default scope of the account is never in the high band.
- A file is staged with a fixed number of database statements, and its rows are inserted together.
- An alias pattern written as a regular expression runs in RE2. Backreferences and lookarounds no longer match.
- An alias change also renames the merchant of pending rows, and queues their batches.
- `POST /api/v1/imports/{id}:reclassify` queues the refresh for the worker. `updated` counts the rows that will be recomputed, and `job_id` names the job, or is null when there is nothing to do.
- A refresh in the worker scores with the fitted model. The explanation of each proposal is stored on the row: the step, the band, the rule, the history count and share, and the three leading scopes and categories of the model. It holds no statement text.
- `GET /api/v1/transactions/{id}/explain` answers with what was stored for the line. A rule saved later is still named in `rule`, and does not change `step`. A line with nothing stored is read from rules and from 24 months of history.
- A retrain reads the newest 50,000 lines. When another model version becomes active, every open batch is refreshed.

### Fixed

- An apply whose job is dead no longer leaves its preview `applying`. The preview is `failed` and can be accepted again.
- A worker that is killed no longer retries the same job for ever, and one failed job no longer stops it or leaves a partial write.
- A command that was started without `DATABASE_URL` no longer uses a local database.
- The nightly work is no longer queued at every poll of 03:00, or missed when the worker is busy then.
- A model that cannot be fitted is no longer fitted again at every poll.
- A refund no longer has zero parts at full confidence.
- A refresh no longer removes the `possible_duplicate_of` warning of a row.
- `:reclassify` no longer replaces model proposals with the account default.
- In a file of several years, an early refund no longer loses its purchase to newer purchases of the same merchant.
- A rule on the account kind, or on the original currency, now gives the same proposal at import and at refresh.
- A proposal is no longer stamped with a ruleset version newer than the rules it was made with.
- A split template with fixed parts larger than a small line no longer fails the whole import.
- A line no longer counts in its own history.
- A database password with `%` no longer breaks the migrations.
- An older model run can become the active one again.
- A revert without `force` no longer refuses a line that nobody edited.
- A revert no longer fails when a duplicate, a rule, a preview, or a statement points at its lines.
- A reverted file can be imported again.
- A duplicate that a person reopens can be confirmed, and two equal withdrawals can both be registered.
- A revert frees the workbook rows that its lines had claimed.
- Two requests can no longer both act on one inbox row, and a background refresh no longer writes over an edit, a confirm, or a revert.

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
