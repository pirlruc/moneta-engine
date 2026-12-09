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
| P0 T1–T3 | Done. `main` is the default branch. Bootstrap is `22184a8`. |
| P0 T4 | [moneta-web](https://github.com/pirlruc/moneta-web) skeleton is on `main`. First commit `dfec87a` (empty remote). That repo's pull request #2 merged the coverage fix (`4e532b7`). |
| P7 T2 | That repo's pull request #3 merged the typed client (`8004f0b`). Money parse round-trips in pt-PT and en. Pagination stops on a repeated cursor. |
| P7 T3a | That repo's pull request #4 merged catalog checks and the pre-login locale (`94753ef`). |
| P7 T3b | That repo's pull request #5 merged the login shell (`30f2e99`). |
| P1 T1 | Merged to `main` in pull request #2 (`69401e6`). |
| P1 schema | Merged to `main` in pull request #3 (`73b2a1c`). |
| P1 T3 auth | Merged to `main` in pull request #4 (`44d1f8f`). |
| P1 T4 CRUD | Merged to `main` in pull request #6 (`9d9b43b`). |
| P1 T5 OpenAPI | Merged to `main` in pull request #8 (`4753819`). |
| P2 T1 | Merged to `main` in pull request #14 (`a43505c`). Sniff and one resource-limited process per file. An upload is not registered. |
| P2 T2 | Merged to `main` in pull request #15 (`da7e43d`). Description folding, the type table, the merchant key, and the row fingerprint. |
| P2 T3 | Merged to `main` in pull request #16 (`733d858`). Checking-account XLS and generic CSV. A balance gap is a warning. The upload is not registered. |
| P2 T4 | Merged to `main` in pull request #17 (`764f5b2`). Card-statement PDF. Printed totals stay on the statement. The upload is not registered. |
| P2 T5 | Merged to `main` in pull request #19 (`8bc6f5f`). Legacy workbook reader. Tables are found by header labels. An anomaly is a code and a row number. Nothing is registered. |
| P3 T1 | Merged to `main` in pull request #21 (`6664ca0`). `allocate` splits a line into minor units that sum to the line. A template only proposes drafts. Nothing is registered. |
| P3 T2 | Merged to `main` in pull request #23 (`2213a4d`). FX fee, refund, card settlement, and cash withdrawal are proposals. A proposal does not register either side. The cash mirror is created only when a person confirms. |
| P3 T3a | Merged to `main` in pull request #25 (`6dd59e1`). `compile_regex` compiles a pattern with RE2. An invalid pattern is `invalid_regex` and keeps the caller's JSON Pointer. The match tree, actions, and limits were already in contracts. A rule never confirms a line. |
| P3 T3b | Merged to `main` in pull request #27 (`6ca72ac`). `compile_ruleset` orders the active rules and `evaluate` returns a proposal. The first classify or split decides. Every matching tag rule adds its tags. The reference walk agrees on the failed pointers. A trace is present only when explain is requested. Nothing is registered. |
| P3 T3c | Merged to `main` in pull request #29 (`85962fd`). `lint_rules` and `suggest_rules` read confirmed lines the caller supplies. Findings are unreachable, conflict, never-matched after 30 days, a one-fifth override rate from five hits, an archived code, and a match of more than 10 percent. A suggestion needs five lines in the window and a 95 percent share, and it is skipped when a rule already decides the merchant or the person dismissed or snoozed it. Nothing is registered. |
| P3 T4 | Merged to `main` in pull request #31 (`2895848`). `match_history` proposes a label or a stable split when three lines of the same merchant and sign share it at 80 percent. `train_model` fits two logistic-regression heads in memory and does not pickle them. `evaluate_samples` holds out the last six months and keeps the high-confidence threshold at or above 0.85. A proposal does not register a line. |
| P3 T5 | Merged to `main` in pull request #33 (`dbf1b0a`). `classify_batch` runs linkers, then rules, then history, then the model, then the account default. The first decisive step wins. An explanation is present only when the caller asks for one. A proposal does not register a line. |
| P4 T1 | Merged to `main` in pull request #35 (`26da215`). `POST /api/v1/imports` stages a file in the inbox. The same file hash is `already_imported`. A registered or pending fingerprint is skipped. A close ledger line stays pending with a warning. `POST /api/v1/imports/{id}:revert` discards the inbox rows and this batch's registered lines, and refuses when one was edited after confirmation. The file bytes are not stored. Nothing is registered by the upload. |
| P4 T1b | Merged to `main` in pull request #37 (`f4655d5`). `GET /api/v1/staging/rows` and `GET /api/v1/staging/summary` read the inbox. `PATCH` replaces a proposal and recomputes its hash. `POST /api/v1/staging/rows/{id}:confirm` registers the row, and every pending member of its confirmation group, when the hash matches. `POST /api/v1/staging:confirm` does the same for up to 200 rows and refuses `attestation_mismatch`. Skip and reopen do not register a line. A stale hash is `proposal_changed`. An unknown scope is `scope_required`. A withdrawal also writes the cash-account mirror. |
| P4 T2 | Merged to `main` in pull request #39 (`c812b76`). `GET /api/v1/transactions` lists registered lines. `GET` and `PATCH /api/v1/transactions/{id}` read a line and replace its note. `PUT .../allocations` replaces the parts. `POST /api/v1/transactions:bulk-update` sets labels on every part of up to 500 lines. `POST` and `DELETE .../links` add and remove a manual link. `POST /api/v1/transactions` registers a cash line; the form is the confirmation. The allocation-sum trigger is `422 allocation_sum_mismatch`. An imported line is still registered only through confirm. |
| P4 T3 | Merged to `main` in pull request #41 (`5c7b49a`). `GET/POST /api/v1/split-templates`, `PATCH/DELETE /api/v1/split-templates/{id}`, and `POST /api/v1/split-templates:preview` save and apply a split. A preview proposes parts and does not register a line. `PUT /api/v1/transactions/{id}/allocations` and `POST /api/v1/transactions:bulk-update` require an attestation when the money in a scope changes, and a mismatch is `409 attestation_mismatch` with nothing written. A label change that leaves scopes alone does not. |
| P4 T4 | Merged to `main` in pull request #43 (`3fb1d80`). `moneta worker` claims one due `job` with `FOR UPDATE SKIP LOCKED`. A transport error waits, and the third one is `dead`. `GET /api/v1/model` reads the active run. `POST /api/v1/model:retrain` queues one. `GET /api/v1/jobs/{id}` reads its status. A finished batch queues a retrain, every 20 confirmations wait 60 seconds, and 03:00 UTC queues one per day. The fitted heads stay in process memory. A job does not register a line. |
| P4 T5 | Merged to `main` in pull request #45 (`fb0550c`). `GET/POST /api/v1/rules`, `PATCH /api/v1/rules/{id}` with `If-Match`, archive, restore, duplicate, reorder, and bulk. `GET/POST/PATCH /api/v1/rule-groups`. Revisions are append-only. A stale rule version is `412 rule_version_conflict`. A stale reorder is `409 ruleset_changed`. Deactivating a category or subcategory, or deleting a template, that an active rule names is `409 referenced_by_rules` unless `disable_rules=true`. Merging subcategories rewrites the rule and records a revision noted `merge`. A rule does not register a line. |
| P4 T6 | `POST /api/v1/rules:validate` and `POST /api/v1/rules:test` score an unsaved draft. `POST /api/v1/rules/from-transaction/{id}` prefills a match from a registered line or a staged row and does not save it. `GET /api/v1/transactions/{id}/explain` returns the trace. `POST /api/v1/imports/{id}:reclassify` and a `reclassify_staging` job recompute proposals for pending rows that have not been edited. Saving a rule queues one such job per open batch. None of these register a line. |
| P4 T7 | Merged to `main` in pull request #49 (`8bd86a3`). `POST /api/v1/reclassify-runs` stores a preview of one rule or the active ruleset against registered lines. `GET` lists the preview and its items. `POST ...:apply` with `If-Match` queues `apply_reclassify_run` and the worker writes the accepted lines in one transaction. `POST ...:revert` restores a line that still matches the applied parts. A preview does not register a line. |
| P4 T8 | Merged to `main` in pull request #51 (`ea4a797`). `GET` and `POST /api/v1/rules:lint` read and queue findings. `GET /api/v1/rule-suggestions`, `POST ...:accept`, and `POST ...:dismiss` handle history suggestions. `GET /api/v1/rules:export` and `POST /api/v1/rules:import` copy the active ruleset. A ruleset change debounces one `lint_rules` job by 30 seconds. Nightly and a finished batch queue `suggest_rules`. Accept returns the stored draft and does not save a rule. Saving or deleting a merchant alias queues `recompute_merchant_keys`, which rewrites `txn.merchant_key` and leaves the description and `updated_at` alone. None of these register a line. |
| P5 T1 | Merged to `main` in pull request #53 (`70a3014`). `migrate-legacy` reads a workbook and writes scopes, members, subcategories, tags, and unapplied `legacy_label_map` rows. A detail used five times becomes a subcategory. A rarer detail becomes `Outros` plus a tag. `Place - Detail` becomes a trip tag when the detail is already frequent and the place occurs three times. Exactly two personal scopes record an even split. An unknown category or scope writes nothing. A dry run registers nothing. |
| P5 T2 | Merged to `main` in pull requests #55 (`39b5626`), #57 (`610ca91`), and #59 (`ea74165`). `migrate-legacy --apply --user` registers bank, cash, card, cashback, and adjustment rows on or before the cutoff as `legacy` lines confirmed by that user. Consecutive bank rows that share a date, a description, and a sign become one line, and a fee or tax stays alone. Later bank, cash, and card rows are staged in `legacy_overlap`. A positive withdrawal is stored as a debit. `Cetelem -` and `Plutus -` choose those accounts; Plutus and Barclays are closed. A card line links to the free bank settlement on the same value date. Cashback is stored under its programme, and only Cetelem is active. A dated adjustment needs the two personal members. An undated label is reference income, fourteen months, from the sheet start. When a pending import matches staged rows of the same day and description whose amounts sum to the line, the proposal carries those parts. Confirming it removes the staged rows. A line that does not match still uses the classifier. |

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

`contracts` (`moneta_contracts`), `ingest` (`moneta_ingest`), `classify` (`moneta_classify`), `api` (`moneta`). Dependency direction is api → classify and ingest → contracts. Contracts hold the typed payloads. The API package holds the SQLAlchemy models and Alembic revisions under `api/migrations`. `classify_batch` runs linkers, rules, history, the model, and the account default, in that order. The first decisive step wins. An explanation is present only when requested. It does not register a line. `match_history` copies a repeated label or a stable split from confirmed lines the caller supplies. `train_model` fits scope and category heads in process memory. `evaluate_samples` scores a time split and records which step answered. None of them registers a line. Ingest sniffs an upload and runs a registered parser in a fresh process. `install()` on the workbook module registers the checking-account parser for OLE2 bytes. `install()` on the card module registers the PDF parser. The legacy workbook reader is separate from that registry: it reads xlsx and xlsb by header labels and returns rows plus anomaly codes. CSV parsing takes a saved profile; the checking-account profile is one of those profiles. A balance that does not continue the previous balance is a `balance_mismatch` note, not a failed parse. A card statement keeps the printed amount signs and the printed totals. Normalization folds a description, classifies it from a fixed prefix table, and builds a merchant key and a SHA-256 fingerprint. `allocate` splits a proposal into minor units with exact fractions. A template application returns drafts and does not register a line. Linkers propose an FX-fee, refund, card-settlement, or cash-withdrawal relationship and copy a parent's split by ratio. They do not import ingest and they do not write a row. Do not register an imported line without an explicit confirmation. Regex length is checked in contracts. `compile_regex` compiles with RE2, caps memory at 1 MiB, and searches without anchoring. An invalid pattern is `invalid_regex`. RE2's own log is off, so the pattern is not written to stderr. A merchant alias regex longer than 200 characters, or one `re` cannot compile, is skipped. `fold_label` lives in contracts. Ingest re-exports it. `compile_ruleset` compiles the active rules in priority order, and `evaluate` proposes a category, a split template, or tags. It does not call `allocate` and it does not register a line. A trace is omitted unless the caller asks for an explanation. `lint_rules` and `suggest_rules` are pure. They do not open the database and they do not register a line. A suggestion is a proposal the person may save later. `POST /api/v1/imports` stores the file hash, the name, and inbox rows. It does not store the file bytes and it does not insert a ledger line. The same hash is `already_imported`. An exact fingerprint already in the ledger or in another open batch is skipped. A close ledger line stays pending. Revert deletes the inbox rows and this batch's registered lines and keeps the batch row, so the hash stays unique. A line edited after confirmation blocks revert until `force` is set. Confirm is the only inbox route that inserts a ledger line from a file. A cash line can also be registered by `POST /api/v1/transactions`, and that form submission is the confirmation. `updated_at` has no database `onupdate`, so a note, allocation, link, or bulk edit sets it in the route. Revert treats `updated_at` after `confirmed_at` as an edit. A new cash line sets both clocks together. The allocation-sum trigger fires at commit and the API maps that message to `422 allocation_sum_mismatch`. Replacing allocations or bulk-updating a scope requires the per-scope attestation when the money in a scope changes; a mismatch writes nothing. A category, subcategory, or tag change does not. `POST /api/v1/split-templates:preview` applies a saved or inline template and does not register a line. Saving a template bumps `ruleset_version` through the existing trigger. The client sends the proposal hash it was shown; a mismatch is `proposal_changed` and nothing is written. A bulk confirm recomputes the per-scope attestation and refuses `attestation_mismatch`. Rows that share a `group_id` are registered together, and a bulk confirm must list every pending member. A withdrawal confirmation also writes a positive transfer on the cash account. The upload does not assign `group_id`; a card-settlement link is not created here. `POST /api/v1/model:retrain` queues a job. The worker fits the model in memory and stores metrics on `model_run`. It does not register a line and it does not write the fitted heads to disk. Saving a rule bumps `ruleset_version` through the existing trigger, writes a revision, and queues one `reclassify_staging` job per open batch. The job and `POST /api/v1/imports/{id}:reclassify` recompute proposals and `proposal_hash` for pending rows the person has not edited, and they store `proposal_ruleset_version`. An edited row is left alone. A new upload compiles the active rules, including a rule whose group is enabled. None of this registers a line. `POST /api/v1/rules:test` caps the registered-line scan at 50 000. An in-memory pass of 50 000 identical synthetic lines took 0.150 s. `from-transaction` returns a classify action for the first part when a line has several parts, because a split needs a saved template. `If-Match` is the rule version. Reorder sends `ruleset_version` and every active id. Priorities become 10, 20, 30 in one transaction. `POST /api/v1/reclassify-runs` previews a rule or the active ruleset on registered lines and stores only the lines that would change. A fallback proposal is not a change. A line with a manual part is skipped unless `include_manual` is set. A derived line (`to_txn_id` of a link) is skipped. Apply sends `If-Match` of `result_hash`. A wrong hash or a moved `ruleset_version` marks the preview `stale` and is `409 preview_stale`. A missing `If-Match` is `428`. Scope changes apply only for the listed ids, and they reuse the scope attestation. Label-only changes apply when `accept_label_changes` is true. The worker writes every accepted line in one transaction, stamps `rule_id` only for a single-rule preview, and copies the parent's first part onto an `fx_fee` child. A second apply of an already applied preview returns `written: 0`. Revert restores `before` only while the current parts still equal `after`. Previews older than 180 days are deleted at the start of a worker pass. The audit row records the applying user. None of this registers an imported line.

## Known pitfalls

- `scripts/check-submodule-pins.sh` reads `HEAD:path`. Stage the gitlinks before the first commit, or the index fallback applies only when `HEAD` does not exist.
- Personal data files are rejected even when gitignored if they get force-added. The check reads `git ls-files`.
- `ghcr.io/pirlruc/ci-lint` and `ghcr.io/pirlruc/ci-python` are private. This repository can pull them after the package grant. `.syft.yaml` excludes the `.devops` checkout from the app SBOM so the toolchain's `filelock` findings are not scored as this application's.
- Radon maintainability is per file and the floor is 40. Keep the rule walker split across `rules.py`, `rule_text.py`, and `rule_numbers.py`. Keep the evaluator split across `rule_compile.py`, `rule_nodes.py`, `rule_reference.py`, and `rule_values.py`. Keep ledger models split across `accounts`, `statement`, `transactions`, `import_rows`, `allocations`, `rule_tables`, `runs`, and `reporting`.
- The allocation-sum trigger is deferred, so it fires at commit. A host pytest uses `localhost:54329`; the CI container uses `host.docker.internal:54329`.
- Ruff `D107` is ignored. Google style and pydoclint document `__init__` on the class.
- CI branch coverage includes migrations and tests. Local pytest does not. Pylint cannot import `auth_support` unless `[tool.pylint.main] init-hook` appends `api/tests`.
- `scripts/export-openapi.py` writes `openapi.json` from the registered routes without opening a database. The diff workflow runs `scripts/openapi-diff.sh` from this repository. A missing script fails the job once the document exists on the base ref.
- `Problem.code` is an open string in `openapi.json`. The web catalog check reads an error-code enum and currently matches an empty set.
- The parse pool is one `forkserver` process per file. That process sets `RLIMIT_AS` to 512 MiB and `RLIMIT_CPU` to 30 seconds, and a timeout terminates it. `ParseError` carries a code, a row, and a column name, never cell text.
- Workbook, CSV, and PDF fixtures are built in the test process. A statement file is not committed. The data-file check requires `SYNTHETIC-FIXTURE` on any synthetic fixture that is committed. An account hint is part of the parse result and must not be written to a log.
- The legacy reader locates a table by a contiguous header, not by a sheet name. Header labels are the contract. An anomaly records the table, the spreadsheet row, and a code (`bad_date`, `bad_amount`, `incomplete`). It does not record cell text. The xlsb success path is exercised with a stand-in book.
- `python -m moneta_ingest <path>` prints word positions for a local PDF and writes nothing. Its output stays on the terminal.
- `google-re2` is a manylinux wheel (BSD). Keep `log_errors` off on its options. Turning it on writes the rejected pattern to stderr.
- scikit-learn stays in process. Do not write the fitted heads to disk. A retrain job stores metrics only. The nightly queue is 03:00 UTC, and the confirmation debounce is 60 seconds after every 20 registered lines.
- Archiving a rule clears `priority` in the same update that sets `archived_at`. Restoring computes the next priority first, then clears `archived_at`. A query between the two assignments flushes a row the check rejects. An omitted priority is last (`max + 10`), not an overlap slot. Reorder locks `ruleset_version`. Saving a rule queues `reclassify_staging` and still does not register a line. A pending row with `edited` set is not overwritten. The rule test scans at most 50 000 registered lines. An in-memory pass of 50 000 identical synthetic lines took 0.150 s.
- A rule export contains merchant names. `*.moneta-rules.json` is gitignored. Do not commit an export. Lint debounce is not the inbox reclassify. Suggestion accept does not save a rule. Alias recompute does not set `updated_at`, so a later revert does not treat that line as edited. Correction-count suggestions are not implemented.
- `migrate-legacy` without `--apply` writes the label map and scopes and does not register a line. `--apply --user` registers bank, cash, card, cashback, and adjustment rows and stages later bank, cash, and card rows. A missing user does not open the file. A second run skips a line it already stored. A card line with no free bank settlement is counted as unlinked and still registered. Confirming an import whose proposal came from staged overlap removes those rows. A refresh keeps that proposal.
- Inbox `reclassify_staging` refreshes pending unedited proposals. A reclassify run is a separate preview of already registered lines. Apply writes those lines in one transaction; it does not slice them, and it does not register an imported line. Revert leaves a line that was edited after the apply. A linked fee follows its parent; the fee line itself is not rewritten by the preview. Previews older than 180 days are deleted when the worker starts. There is no `applied_by` column: the applying user is the audit row. A ruleset change queues one `lint_rules` job and postpones it 30 seconds; a manual or nightly payload includes `reason` and is left alone. `suggest_rules` runs at 03:00 UTC and when a batch becomes done. Accepting a suggestion does not save a rule. Dismiss without `snooze_days` is permanent, and a snooze stays `open`. Import appends a new rule and sets `origin` to `imported`. Apply with any error writes nothing. Alias recompute does not set `updated_at`. Repeated corrections do not create suggestions. None of this registers an imported line.
- An upload is staged, not registered. The file bytes are not stored. Revert keeps the batch row so the same file stays `already_imported`. A possible duplicate is a field inside the proposal document, not a new column.
- Confirm registers a line only when the proposal hash matches. A confirmation group is every pending row with the same `group_id`. The upload leaves `group_id` empty. A withdrawal confirm needs a cash account. A card-settlement link is not written by this route.
- A note, allocation, bulk label, or link edit must set `updated_at`. The column default runs on insert only. Manual entry is cash only and is already confirmed. An imported line is still registered only through confirm. A scope move on a registered line is refused unless the attestation matches the resulting scopes. Template part kinds are `Literal` values so the API can publish the union.
- `moneta_ingest.probe_calls` exists so a test parser can be unpickled in the child. Call those functions in-process as well: the child runs outside the coverage process. The quality job typechecks and documents the tests.

## Suggested next work

1. Run the local parity report on the machine. Do not commit its contents or refer to them.
2. The release workflow runs on the first `v*` tag and attaches `openapi.json`.

## Recent history

- `chore(scaffold): bootstrap the moneta-engine workspace` — pins, four members, data-file guard, CI caller. On `feature-bootstrap`.
- Pull request #2 merged the contracts onto `main` (`69401e6`).
- Pull request #3 merged the ledger schema onto `main` (`73b2a1c`).
- Pull request #4 merged sign-in onto `main` (`44d1f8f`). Sessions store HMAC-SHA256 digests. Login is the only mutation without a CSRF header. Lockout is in-process.
- Pull request #6 merged the household and taxonomy routes onto `main` (`9d9b43b`). Lists are cursor pages. A subcategory merge rewrites references and deletes the source. Seeded category labels are checked for pt-PT and en.
- Pull request #8 merged the OpenAPI export onto `main` (`4753819`). `scripts/export-openapi.py` writes `openapi.json`. The diff workflow treats a new document as new.
- [moneta-web](https://github.com/pirlruc/moneta-web) pull request #2 merged the coverage fix onto its `main` (`4e532b7`). Node's lcov reporter needs `coverage/` to exist, and a bare `coverage/` gitignore hid `src/coverage`.
- [moneta-web](https://github.com/pirlruc/moneta-web) pull request #3 merged the typed client (`8004f0b`). Login is the only mutation that omits `X-CSRF-Token`.
- [moneta-web](https://github.com/pirlruc/moneta-web) pull request #4 merged catalog checks and the pre-login locale (`94753ef`).
- [moneta-web](https://github.com/pirlruc/moneta-web) pull request #5 merged the login shell (`30f2e99`). Sign-in keeps invalid credentials and lockout on the form, then opens `/dashboard` in the server locale.
- Pull request #13 merged the login-shell handoff (`c6da5cf`).
- Ingest accepts PDF, OLE2, xlsx, and delimited text by signature. Random bytes raise `ParseError` and nothing is written to the ledger.
- Pull request #14 merged sniffing onto `main` (`a43505c`). Each file is parsed in its own process.
- Pull request #15 merged description folding and fingerprints onto `main` (`da7e43d`).
- Pull request #16 merged the checking-account workbook and CSV parsers onto `main` (`733d858`). A balance gap is a warning.
- Pull request #17 merged the card-statement PDF parser onto `main` (`764f5b2`). Fixtures are drawn in the test process.
- Pull request #18 merged the card-parser handoff onto `main` (`961def7`).
- Pull request #19 merged the legacy workbook reader onto `main` (`8bc6f5f`). A bad cell is an anomaly code. Nothing is registered.
- Pull request #20 merged the workbook handoff onto `main` (`460017c`).
- Pull request #21 merged allocation onto `main` (`6664ca0`). A template proposes drafts and does not register the line.
- Pull request #22 merged the allocation handoff onto `main` (`5472845`).
- Pull request #23 merged the linkers onto `main` (`2213a4d`). A proposal does not register either side. The cash mirror waits for confirmation.
- Pull request #24 merged the linker handoff onto `main` (`e25348d`).
- Pull request #25 merged RE2 pattern compilation onto `main` (`6dd59e1`). An invalid pattern is a contract error and is not written to the process log.
- Pull request #26 merged the RE2 handoff onto `main` (`17bdf40`).
- Pull request #27 merged rule evaluation onto `main` (`6ca72ac`). The first classify or split decides, tag rules add tags, and the reference walk agrees. Nothing is registered.
- Pull request #28 merged the evaluator handoff onto `main` (`f14a3d8`).
- Pull request #29 merged rule lint and suggestions onto `main` (`85962fd`). A suggestion does not create a rule, and nothing is registered.
- Pull request #30 merged the lint handoff onto `main` (`9f08ef6`).
- Pull request #31 merged history matching and the in-memory model onto `main` (`2895848`). The high-confidence threshold stays at or above 0.85. Nothing is registered.
- Pull request #32 merged the history-model handoff onto `main` (`93a98c4`).
- `classify_batch` proposes one label per line and can explain which step won. Nothing is registered.
- Pull request #33 merged pipeline orchestration onto `main` (`dbf1b0a`). A proposal does not register a line.
- Pull request #34 merged the pipeline handoff onto `main` (`e5d22b4`).
- Pull request #35 merged the import inbox onto `main` (`26da215`). An upload is staged. The same file is refused, an exact line is skipped, and a close line stays pending. Revert discards the inbox and this batch's registered lines. The upload does not register a line.
- Pull request #36 merged the import handoff onto `main` (`b59cf64`).
- Pull request #37 merged inbox confirmation onto `main` (`f4655d5`). Confirm registers a staged row when the proposal hash matches, and a bulk confirm checks the per-scope attestation. Skip and reopen do not register a line.
- Pull request #38 merged the inbox-confirmation handoff onto `main` (`abbb0cb`).
- Pull request #39 merged the transactions API onto `main` (`c812b76`). A note, the parts, a bulk label change, and a manual link edit the line and bump `updated_at`. A cash form registers a line. The allocation-sum trigger is `422 allocation_sum_mismatch`. An imported line is still registered only through confirm.
- Pull request #40 merged the transactions handoff onto `main` (`2c355c8`).
- Pull request #41 merged split templates and scope attestation onto `main` (`5c7b49a`). A preview proposes parts and does not register a line. A scope move on a registered line requires an attestation, and a mismatch writes nothing.
- Pull request #42 merged the split-template handoff onto `main` (`592ec51`).
- Pull request #43 merged the retrain worker onto `main` (`3fb1d80`). `GET /api/v1/model` reads the active run and `POST /api/v1/model:retrain` queues one. The fitted heads stay in memory. A job does not register a line.
- Pull request #44 merged the retrain handoff onto `main` (`56eb739`).
- Pull request #45 merged rule lifecycle onto `main` (`fb0550c`). `If-Match` is the rule version. A category, subcategory, or template an active rule names stays unless `disable_rules=true`. A rule does not register a line.
- Pull request #46 merged the rule-lifecycle handoff onto `main` (`f892406`).
- Pull request #47 merged rule testing and inbox refresh onto `main` (`2639f5e`). `rules:validate`, `rules:test`, `from-transaction`, and `transactions/{id}/explain` try a draft or explain a line. Saving a rule queues `reclassify_staging` for each open batch. An edited inbox row is left alone. Nothing is registered.
- Pull request #48 merged the rule-test handoff onto `main` (`99d02c0`).
- Pull request #49 merged reclassify runs onto `main` (`8bd86a3`). A preview does not change a registered line until a person accepts it. Revert leaves a line that was edited after the apply. Nothing is registered.
- Pull request #51 merged lint, suggestions, and portable rules onto `main` (`ea4a797`). A finding, a suggestion, an export, and an alias recompute do not register a line.
- Pull request #52 merged the ruleset-diagnostics handoff onto `main` (`013d6c3`).
- Pull request #53 merged the legacy label map onto `main` (`70a3014`). A dry run writes the label map and scopes. `--apply` does not read the file. Nothing is registered.
- Pull request #55 merged legacy bank apply onto `main` (`39b5626`). `--apply --user` registers bank lines and stages later rows. A dry run still registers nothing.
- Pull request #57 merged legacy cash, card, cashback, and adjustment apply onto `main` (`610ca91`). A positive withdrawal is stored as a debit. A card line links to a free bank settlement.
- Pull request #59 merged overlap carry onto `main` (`ea74165`). A confirmed import that matches staged rows keeps those labels and removes the rows. A line that does not match still uses the classifier.

## Auth notes

- Cookies are `__Host-moneta_session` (HttpOnly) and `__Host-moneta_csrf` (readable). Mutating routes other than login require `X-CSRF-Token`.
- Startup refuses a secret under 32 bytes, an empty household unless `MONETA_BOOTSTRAP=true`, or a non-loopback bind unless `MONETA_TRUSTED_PROXY=true`.
- Five bad passwords lock the account for one minute, doubling up to 60. Five login attempts per minute per IP. A restart clears both counters.
- Keep a test file's radon maintainability at or above 40. Radon counts `assert` toward complexity, and the cap is 8.
- Auth tests apply Alembic on session start. CI Postgres is empty until that upgrade; a host database may already be at head.

*Last updated: 2026-12-09*
