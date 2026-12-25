"""Problem responses, and the one table of error codes.

Every code the API answers with is here, with its status and its title. A route that words a
code for its own subject names the subject, and the wording is in this table too.
"""

from enum import StrEnum, auto

from starlette.responses import JSONResponse, Response

from moneta_contracts.api import Problem
from moneta_contracts.errors import FieldError


def finish[ResponseT: Response](response: ResponseT) -> ResponseT:
    """Add the headers every response carries.

    Returns:
        The same response.
    """
    response.headers["cache-control"] = "no-store"
    response.headers["x-content-type-options"] = "nosniff"
    return response


class ErrorCode(StrEnum):
    """Every `code` a problem can carry.

    The OpenAPI document publishes the list as a closed enum, so adding a code is a change the
    breaking-change check refuses once the list is on the default branch.
    """

    ALLOCATION_SUM_MISMATCH = auto()
    ALREADY_IMPORTED = auto()
    ATTESTATION_MISMATCH = auto()
    BAD_AMOUNT = auto()
    BAD_DATE = auto()
    BALANCE_MISMATCH = auto()
    BODY_TOO_LARGE = auto()
    BUSY = auto()
    CASH_ACCOUNT_REQUIRED = auto()
    CONFLICT = auto()
    CSRF_MISMATCH = auto()
    CSRF_REQUIRED = auto()
    DATABASE_UNAVAILABLE = auto()
    DISABLED = auto()
    EDITED_AFTER_CONFIRM = auto()
    EMPTY = auto()
    ENCRYPTED_PDF = auto()
    FIXED_EXCEEDS = auto()
    GROUP_INCOMPLETE = auto()
    HEADER_MISSING = auto()
    INTERNAL_ERROR = auto()
    INVALID_BODY = auto()
    INVALID_CREDENTIALS = auto()
    INVALID_CURSOR = auto()
    INVALID_REGEX = auto()
    LAYOUT_UNRECOGNIZED = auto()
    LOCKED = auto()
    MERGE_SELF = auto()
    MIGRATIONS_PENDING = auto()
    MIXED_SHARES = auto()
    NO_TEXT_LAYER = auto()
    NOT_FOUND = auto()
    PARSER_UNAVAILABLE = auto()
    PASSWORD_IS_USERNAME = auto()
    PERCENT_SUM = auto()
    PRECONDITION_REQUIRED = auto()
    PREVIEW_STALE = auto()
    PROPOSAL_CHANGED = auto()
    RATE_LIMITED = auto()
    REFERENCED_BY_RULES = auto()
    RULE_INVALID = auto()
    RULE_ORDER_INVALID = auto()
    RULE_REFERENCE_INVALID = auto()
    RULE_VERSION_CONFLICT = auto()
    RULESET_CHANGED = auto()
    SAME_CATEGORY = auto()
    SCOPE_REQUIRED = auto()
    SHARE_SUM = auto()
    SIGN = auto()
    TIMEOUT = auto()
    TOO_LARGE = auto()
    TWO_REMAINDERS = auto()
    UNALLOCATED = auto()
    UNAUTHENTICATED = auto()
    UNSUPPORTED_TYPE = auto()


_UNREADABLE = "The file could not be parsed."

ERRORS: dict[ErrorCode, tuple[int, str]] = {
    ErrorCode.ALLOCATION_SUM_MISMATCH: (422, "The parts do not add up to the line."),
    ErrorCode.ALREADY_IMPORTED: (409, "This file was already imported."),
    ErrorCode.ATTESTATION_MISMATCH: (409, "The scope summary does not match."),
    ErrorCode.BAD_AMOUNT: (422, _UNREADABLE),
    ErrorCode.BAD_DATE: (422, _UNREADABLE),
    ErrorCode.BALANCE_MISMATCH: (422, _UNREADABLE),
    ErrorCode.BODY_TOO_LARGE: (413, "The body is too large."),
    ErrorCode.BUSY: (503, "Too many passwords are being checked. Try again."),
    ErrorCode.CASH_ACCOUNT_REQUIRED: (422, "A cash account is required."),
    ErrorCode.CONFLICT: (409, "That value is already in use."),
    ErrorCode.CSRF_MISMATCH: (403, "The CSRF token does not match."),
    ErrorCode.CSRF_REQUIRED: (403, "The CSRF header is required."),
    ErrorCode.DATABASE_UNAVAILABLE: (503, "The database is unavailable."),
    ErrorCode.DISABLED: (403, "This account is disabled."),
    ErrorCode.EDITED_AFTER_CONFIRM: (409, "A confirmed line was edited."),
    ErrorCode.EMPTY: (422, "A line needs a part."),
    ErrorCode.ENCRYPTED_PDF: (422, _UNREADABLE),
    ErrorCode.FIXED_EXCEEDS: (422, "Fixed parts are larger than the line."),
    ErrorCode.GROUP_INCOMPLETE: (422, "A confirmation group is decided together."),
    ErrorCode.HEADER_MISSING: (422, _UNREADABLE),
    ErrorCode.INTERNAL_ERROR: (500, "The request failed."),
    ErrorCode.INVALID_BODY: (422, "The body is invalid."),
    ErrorCode.INVALID_CREDENTIALS: (401, "The username or password is wrong."),
    ErrorCode.INVALID_CURSOR: (422, "The cursor is invalid."),
    ErrorCode.INVALID_REGEX: (422, "The pattern is invalid."),
    ErrorCode.LAYOUT_UNRECOGNIZED: (422, _UNREADABLE),
    ErrorCode.LOCKED: (429, "This account is temporarily locked."),
    ErrorCode.MERGE_SELF: (422, "A subcategory cannot be merged into itself."),
    ErrorCode.MIGRATIONS_PENDING: (503, "Migrations are not at head."),
    ErrorCode.MIXED_SHARES: (422, "Use percents or ratios, not both."),
    ErrorCode.NO_TEXT_LAYER: (422, _UNREADABLE),
    ErrorCode.NOT_FOUND: (404, "Not found."),
    ErrorCode.PARSER_UNAVAILABLE: (503, "The file could not be read now."),
    ErrorCode.PASSWORD_IS_USERNAME: (422, "The password must not match the username."),
    ErrorCode.PERCENT_SUM: (422, "Percents must cover the line when nothing is left over."),
    ErrorCode.PRECONDITION_REQUIRED: (428, "If-Match is required."),
    ErrorCode.PREVIEW_STALE: (409, "The preview is out of date."),
    ErrorCode.PROPOSAL_CHANGED: (409, "The proposal changed."),
    ErrorCode.RATE_LIMITED: (429, "Too many sign-in attempts."),
    ErrorCode.REFERENCED_BY_RULES: (409, "A rule still uses this."),
    ErrorCode.RULE_INVALID: (422, "The rule is invalid."),
    ErrorCode.RULE_ORDER_INVALID: (422, "The order must list every active rule once."),
    ErrorCode.RULE_REFERENCE_INVALID: (422, "The rule names an unknown code."),
    ErrorCode.RULE_VERSION_CONFLICT: (412, "The rule changed."),
    ErrorCode.RULESET_CHANGED: (409, "The rules changed."),
    ErrorCode.SAME_CATEGORY: (422, "Merge stays inside one category."),
    ErrorCode.SCOPE_REQUIRED: (422, "The account needs a default scope."),
    ErrorCode.SHARE_SUM: (422, "Shares for one date must add up to 10000."),
    ErrorCode.SIGN: (422, "A part has the wrong sign."),
    ErrorCode.TIMEOUT: (422, _UNREADABLE),
    ErrorCode.TOO_LARGE: (422, _UNREADABLE),
    ErrorCode.TWO_REMAINDERS: (422, "A template has at most one remainder."),
    ErrorCode.UNALLOCATED: (422, "The parts leave an amount with no remainder."),
    ErrorCode.UNAUTHENTICATED: (401, "Sign in."),
    ErrorCode.UNSUPPORTED_TYPE: (422, _UNREADABLE),
}

# The same code and status, worded for the subject a route names.
_WORDINGS: dict[tuple[str, ErrorCode], str] = {
    ("inbox", ErrorCode.ATTESTATION_MISMATCH): "The attestation does not match the selected rows.",
    ("inbox", ErrorCode.CONFLICT): "That row is not awaiting confirmation.",
    ("job", ErrorCode.CONFLICT): "The request was refused.",
    ("preview", ErrorCode.CONFLICT): "The preview could not be saved.",
    ("rule", ErrorCode.CONFLICT): "That name is already in use.",
    ("suggestion", ErrorCode.CONFLICT): "That suggestion is not open.",
    ("suggestion", ErrorCode.RULE_INVALID): "The document is invalid.",
    ("suggestion", ErrorCode.RULE_REFERENCE_INVALID): "The document names an unknown code.",
    ("template", ErrorCode.CONFLICT): "That name is already in use.",
    ("template", ErrorCode.EMPTY): "A template needs a part.",
    ("template", ErrorCode.SCOPE_REQUIRED): "The scope is unknown.",
    ("upload", ErrorCode.BUSY): "Too many uploads are in progress.",
    ("upload", ErrorCode.CONFLICT): "Conflict.",
    ("upload", ErrorCode.INVALID_BODY): "The upload is invalid.",
}


def title_of(code: str, about: str | None = None) -> str:
    """Return the title of a code, worded for `about` when the table has that wording.

    A code that is not in the table is a programming error, and raises ValueError.
    """
    known = ErrorCode(code)
    return _WORDINGS.get((about or "", known), ERRORS[known][1])


def problem(
    code: str,
    *,
    about: str | None = None,
    retry_after: int | None = None,
    errors: list[FieldError] | None = None,
) -> JSONResponse:
    """Build an RFC 9457 response for one code. `retry_after` is in seconds.

    A code that is not in the table is a programming error, and raises ValueError.

    Returns:
        A JSON response with media type application/problem+json.
    """
    status = ERRORS[ErrorCode(code)][0]
    body = Problem(
        type="about:blank",
        title=title_of(code, about),
        status=status,
        code=code,
        errors=errors or [],
    )
    headers = None if retry_after is None else {"retry-after": str(retry_after)}
    return finish(
        JSONResponse(
            body.model_dump(),
            status_code=status,
            headers=headers,
            media_type="application/problem+json",
        )
    )
