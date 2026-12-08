"""Rule lifecycle. A rule pre-fills a proposal and does not register a line."""

from collections.abc import Callable
from typing import Annotated
from urllib.parse import parse_qsl
from uuid import UUID

from fastapi import FastAPI, Header, Request
from sqlalchemy.orm import Session as DbSession
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import (
    Bound,
    Clock,
    Opener,
    load_page,
    next_cursor,
    parse_cursor,
    require_user,
)
from moneta.http import commit as commit_db
from moneta.ledger.outcome import Outcome
from moneta.models import Rule
from moneta.rules.actor import Actor
from moneta.rules.bodies import (
    BulkBody,
    GroupBody,
    GroupPatch,
    ReorderBody,
    RestoreBody,
    RuleBody,
    RulePatch,
)
from moneta.rules.document import page_views, ruleset_version, view
from moneta.rules.groups import create_group, page, update_group
from moneta.rules.groups import view as group_view
from moneta.rules.listing import RuleFilter, from_query, origin_ok, query
from moneta.rules.order import bulk_edit, reorder
from moneta.rules.revisions import list_revisions, restore_revision
from moneta.rules.store import archive_rule, create_rule, duplicate_rule, restore_rule, update_rule
from moneta.settings import Settings

_Action = Callable[[DbSession, Actor], Outcome]

_TITLES = {
    "not_found": "Not found.",
    "conflict": "That name is already in use.",
    "rule_version_conflict": "The rule changed.",
    "ruleset_changed": "The rules changed.",
    "rule_invalid": "The rule is invalid.",
    "invalid_regex": "The pattern is invalid.",
    "rule_reference_invalid": "The rule names an unknown code.",
    "rule_order_invalid": "The order must list every active rule once.",
    "referenced_by_rules": "A rule still uses this.",
    "precondition_required": "If-Match is required.",
    "invalid_cursor": "The cursor is invalid.",
    "invalid_body": "The body is invalid.",
}


def add_rule_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the rule and group routes."""
    _add_reads(app, settings, open_db, now)
    _add_writes(app, settings, open_db, now)
    _add_groups(app, settings, open_db, now)


def _add_reads(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the list, read, and history routes."""

    @app.get("/api/v1/rules")
    def list_rules(request: Request) -> Response:
        """List rules. The ETag is the ruleset version.

        Returns:
            One page, or a problem response.
        """
        raw = dict(parse_qsl(request.url.query, keep_blank_values=True))
        chosen = from_query(raw)
        if chosen is None or not origin_ok(chosen.origin):
            return problem(422, "invalid_body", _TITLES["invalid_body"])
        limit = _limit(raw.get("limit"))
        if limit is None:
            return problem(422, "invalid_body", _TITLES["invalid_body"])
        bound = Bound(request, open_db, settings, now)
        return _page(bound, raw.get("cursor"), limit, chosen)

    @app.get("/api/v1/rules/{rule_id}")
    def read_rule(rule_id: UUID, request: Request) -> Response:
        """Read one rule.

        Returns:
            The rule, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, _actor: _read(db, rule_id))

    @app.get("/api/v1/rules/{rule_id}/revisions")
    def read_revisions(rule_id: UUID, request: Request) -> Response:
        """Read the history of one rule.

        Returns:
            The revisions, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, _actor: list_revisions(db, rule_id))


def _add_writes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the mutating rule routes."""
    _add_create(app, settings, open_db, now)
    _add_edit(app, settings, open_db, now)
    _add_order(app, settings, open_db, now)


def _add_create(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register create and duplicate."""

    @app.post("/api/v1/rules", status_code=201)
    def post_rule(body: RuleBody, request: Request) -> Response:
        """Save a rule. It does not register a line.

        Returns:
            The rule, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: create_rule(db, actor, body))

    @app.post("/api/v1/rules/{rule_id}:duplicate", status_code=201)
    def post_duplicate(rule_id: UUID, request: Request) -> Response:
        """Copy a rule. The copy does not register a line.

        Returns:
            The copy, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: duplicate_rule(db, actor, rule_id))


def _add_edit(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register patch, archive, and restore."""

    @app.patch("/api/v1/rules/{rule_id}")
    def patch_rule(
        rule_id: UUID,
        body: RulePatch,
        request: Request,
        if_match: Annotated[str | None, Header()] = None,
    ) -> Response:
        """Edit a rule when If-Match is its current version.

        Returns:
            The rule, or a problem response.
        """
        version = _match(if_match)
        if version is None:
            return problem(428, "precondition_required", _TITLES["precondition_required"])
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: update_rule(db, actor, rule_id, body, version))

    @app.post("/api/v1/rules/{rule_id}:archive")
    def post_archive(rule_id: UUID, request: Request) -> Response:
        """Archive a rule. There is no hard delete.

        Returns:
            The rule, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: archive_rule(db, actor, rule_id))

    @app.post("/api/v1/rules/{rule_id}:restore")
    def post_restore(rule_id: UUID, request: Request) -> Response:
        """Put an archived rule back at the end of the order.

        Returns:
            The rule, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: restore_rule(db, actor, rule_id))

    @app.post("/api/v1/rules/{rule_id}:restore-revision")
    def post_restore_revision(rule_id: UUID, body: RestoreBody, request: Request) -> Response:
        """Copy an old snapshot forward.

        Returns:
            The rule, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: restore_revision(db, actor, rule_id, body))


def _add_order(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register reorder and bulk."""

    @app.post("/api/v1/rules:reorder")
    def post_reorder(body: ReorderBody, request: Request) -> Response:
        """Rewrite priorities. A stale ruleset version writes nothing.

        Returns:
            The count, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: reorder(db, actor, body))

    @app.post("/api/v1/rules:bulk")
    def post_bulk(body: BulkBody, request: Request) -> Response:
        """Enable, disable, archive, or move every listed rule.

        Returns:
            The count, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, actor: bulk_edit(db, actor, body))


def _add_groups(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the group routes."""

    @app.get("/api/v1/rule-groups")
    def list_groups(request: Request, limit: int = 50, cursor: str | None = None) -> Response:
        """List groups.

        Returns:
            One page, or a problem response.
        """
        return load_page(Bound(request, open_db, settings, now), cursor, limit, page, group_view)

    @app.post("/api/v1/rule-groups", status_code=201)
    def post_group(body: GroupBody, request: Request) -> Response:
        """Save a group.

        Returns:
            The group, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, _actor: create_group(db, body))

    @app.patch("/api/v1/rule-groups/{group_id}")
    def patch_group(group_id: UUID, body: GroupPatch, request: Request) -> Response:
        """Rename a group or change its switch.

        Returns:
            The group, or a problem response.
        """
        bound = Bound(request, open_db, settings, now)
        return _run(bound, lambda db, _actor: update_group(db, group_id, body))


def _read(db: DbSession, rule_id: UUID) -> Outcome:
    """Load one rule.

    Returns:
        The rule, or a refusal.
    """
    row = db.get(Rule, rule_id)
    if row is None:
        return Outcome(404, "not_found", {})
    return Outcome(200, None, view(db, row))


def _page(bound: Bound, cursor: str | None, limit: int, chosen: RuleFilter) -> Response:
    """Return one page with the ruleset ETag.

    Returns:
        The page, or a problem response.
    """
    signed = require_user(bound.request, bound.open_db, bound.settings, bound.now)
    if isinstance(signed, JSONResponse):
        return signed
    parsed, error = parse_cursor(cursor)
    if error is not None:
        return problem(422, "invalid_cursor", _TITLES["invalid_cursor"])
    return _listed(bound, parsed, limit, chosen)


def _listed(bound: Bound, parsed: UUID | None, limit: int, chosen: RuleFilter) -> Response:
    """Load one page.

    Returns:
        The page.
    """
    bounded = min(max(limit, 1), 200)
    with bound.open_db() as db:
        rows = query(db, parsed, bounded, chosen)
        ids, nxt = next_cursor([row.id for row in rows], bounded)
        items = page_views(db, rows[: len(ids)])
        body: dict[str, object] = {"items": items, "next_cursor": nxt}
        version = items[0]["ruleset_version"] if items else ruleset_version(db)
        return _sent(db, Outcome(200, None, body), version)


def _run(bound: Bound, action: _Action) -> Response:
    """Run one rule change.

    Returns:
        The JSON result, or a problem response.
    """
    signed = require_user(bound.request, bound.open_db, bound.settings, bound.now)
    if isinstance(signed, JSONResponse):
        return signed
    actor = Actor(UUID(signed.id), bound.now())
    with bound.open_db() as db:
        outcome = action(db, actor)
        version = _etag(outcome)
        return _sent(db, outcome, version)


def _sent(db: DbSession, outcome: Outcome, version: object) -> Response:
    """Commit a success. A refusal rolls the session back.

    Returns:
        The response.
    """
    if outcome.code is not None:
        db.rollback()
        return _refused(outcome)
    if commit_db(db) is not None:
        return problem(409, "conflict", _TITLES["conflict"])
    response = JSONResponse(outcome.body, status_code=outcome.status)
    if isinstance(version, int):
        response.headers["etag"] = f'"{version}"'
    return finish(response)


def _refused(outcome: Outcome) -> JSONResponse:
    """Build a problem, keeping the current rule on a version conflict.

    Returns:
        The problem response.
    """
    code = outcome.code or "conflict"
    payload: dict[str, object] = {
        "type": "about:blank",
        "title": _TITLES.get(code, "The request was refused."),
        "status": outcome.status,
        "code": code,
    }
    if code == "rule_version_conflict":
        payload["rule"] = outcome.body
    elif "rules" in outcome.body or "errors" in outcome.body:
        payload.update(outcome.body)
    return finish(
        JSONResponse(payload, status_code=outcome.status, media_type="application/problem+json")
    )


def _etag(outcome: Outcome) -> object:
    """The ruleset version carried on a rule document.

    Returns:
        The version, or None.
    """
    if "ruleset_version" in outcome.body:
        return outcome.body["ruleset_version"]
    return None


def _limit(raw: str | None) -> int | None:
    """Read the page size. The default is 50.

    Returns:
        The size, or None when it is not an integer.
    """
    if raw is None:
        return 50
    if raw.isdigit():
        return int(raw)
    return None


def _match(raw: str | None) -> int | None:
    """Read If-Match. Quotes are optional.

    Returns:
        The version, or None when the header is missing or not an integer.
    """
    if raw is None:
        return None
    text = raw.strip()
    if text.startswith('"') and text.endswith('"') and len(text) >= 2:
        text = text[1:-1]
    if text.isdigit():
        return int(text)
    return -1
