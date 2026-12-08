"""Why a registered line was proposed this way. The route does not write."""

from uuid import UUID

from fastapi import FastAPI, Request
from starlette.responses import JSONResponse, Response

from moneta.errors import finish, problem
from moneta.http import Clock, Opener, commit, require_user
from moneta.rules.explain import explain_txn
from moneta.settings import Settings


def add_explain_routes(app: FastAPI, settings: Settings, open_db: Opener, now: Clock) -> None:
    """Register the explanation route. It does not register a line."""

    @app.get("/api/v1/transactions/{txn_id}/explain")
    def explain(txn_id: UUID, request: Request) -> Response:
        """Return the pipeline trace for one registered line.

        Returns:
            The trace, or a missing line.
        """
        signed = require_user(request, open_db, settings, now)
        if isinstance(signed, JSONResponse):
            return signed
        with open_db() as db:
            outcome = explain_txn(db, txn_id)
            if outcome.code is not None:
                db.rollback()
                return problem(outcome.status, outcome.code, "Not found.")
            if commit(db) is not None:
                return problem(409, "conflict", "That value is already in use.")
            return finish(JSONResponse(outcome.body))
