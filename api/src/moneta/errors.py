"""Problem responses. One helper stamps the headers every response carries."""

from starlette.responses import JSONResponse, Response

from moneta_contracts.api import Problem


def finish[ResponseT: Response](response: ResponseT) -> ResponseT:
    """Add the headers every response carries.

    Returns:
        The same response.
    """
    response.headers["cache-control"] = "no-store"
    response.headers["x-content-type-options"] = "nosniff"
    return response


_CATALOG: dict[str, tuple[int, str]] = {
    "not_found": (404, "Not found."),
    "conflict": (409, "That value is already in use."),
    "share_sum": (422, "Shares for one date must add up to 10000."),
    "invalid_cursor": (422, "The cursor is invalid."),
    "unauthenticated": (401, "Sign in."),
    "merge_self": (422, "A subcategory cannot be merged into itself."),
    "same_category": (422, "Merge stays inside one category."),
}


def coded(code: str) -> JSONResponse:
    """Build a problem from the shared error table.

    Returns:
        The problem response for `code`.
    """
    status, title = _CATALOG[code]
    return problem(status, code, title)


def problem(status: int, code: str, title: str, *, retry_after: int | None = None) -> JSONResponse:
    """Build an RFC 9457 response. `retry_after` is in seconds.

    Returns:
        A JSON response with media type application/problem+json.
    """
    body = Problem(type="about:blank", title=title, status=status, code=code)
    headers = None if retry_after is None else {"retry-after": str(retry_after)}
    return finish(
        JSONResponse(
            body.model_dump(),
            status_code=status,
            headers=headers,
            media_type="application/problem+json",
        )
    )
