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


def problem(status: int, code: str, title: str) -> JSONResponse:
    """Build an RFC 9457 response.

    Returns:
        A JSON response with media type application/problem+json.
    """
    body = Problem(type="about:blank", title=title, status=status, code=code)
    return finish(
        JSONResponse(
            body.model_dump(),
            status_code=status,
            media_type="application/problem+json",
        )
    )
