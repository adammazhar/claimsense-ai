"""The co-pilot API. Every /v1 route needs a bearer token: the adjuster's seat token (D-033).

A request without one is still sent to the door, only so the door refuses it and writes the audit row.
Nothing runs for it, and if the door is down the answer is 503 (D-043).

The API doesn't decide who the caller is or what they may see. It forwards the token to the MCP door
on the request's own connection (the simulated on-behalf-of exchange), and the door resolves it to a
seat and enforces scope in code before any agent runs (D-031, D-034). A door refusal comes back to the
caller as the door's structured error, unchanged:

    401 unauthenticated    403 forbidden_scope    404 not_found (supervisors only)
    409 idempotency_conflict    422 invalid_argument    429 rate_limited    503 upstream_unavailable

Routes:
    POST /v1/claims/{claim_id}/recommendation       the first pass: a draft recommendation
    POST /v1/claims/{claim_id}/escalation           escalate to SIU or a supervisor; no model (D-049)
    GET  /v1/claims/{claim_id}/clauses/{clause_id}  one cited clause's wording, for the screen (D-048)
    GET  /health, /metrics, /, /app.js, /app.css     public: no claim data (D-043, D-047, D-048)
"""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError

from . import metrics
from .contracts import (
    DoorError,
    DoorErrorCode,
    ErrorCode,
    ErrorResponse,
    EscalationRequest,
    RecommendationResponse,
    RecommendRequest,
)
from .door_client import DoorCallError, HttpDoorConnector
from .mock_brain import brain_from_name
from .pipeline import ACTION, Pipeline

logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpx2").setLevel(logging.WARNING)

HTTP_STATUS = {
    DoorErrorCode.UNAUTHENTICATED: 401,
    DoorErrorCode.FORBIDDEN_SCOPE: 403,
    DoorErrorCode.NOT_FOUND: 404,
    DoorErrorCode.IDEMPOTENCY_CONFLICT: 409,
    DoorErrorCode.INVALID_ARGUMENT: 422,
    DoorErrorCode.RATE_LIMITED: 429,
    DoorErrorCode.UPSTREAM_UNAVAILABLE: 503,
}
_CORRELATION = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
STATIC = Path(__file__).parent / "static"
# The page is static and same-origin: no inline script, no third party, never framed.
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                               "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def _validation_error(message: str) -> JSONResponse:
    body = ErrorResponse(code=ErrorCode.VALIDATION_FAILED, message=message, request_id=f"req-{uuid4().hex[:12]}",
                         retryable=False)
    return JSONResponse(status_code=422, content=body.model_dump(mode="json"))


def door_error_response(error: DoorError) -> JSONResponse:
    headers = {"Retry-After": str(max(1, round(error.retry_after)))} if error.retry_after else {}
    if error.correlation_id:
        headers["X-Correlation-Id"] = error.correlation_id
    return JSONResponse(status_code=HTTP_STATUS[error.code], content={"error": error.model_dump(mode="json")},
                        headers=headers)


def _bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    return token.strip() if scheme.lower() == "bearer" and token.strip() else None


def _correlation(header: str | None) -> str:
    return header if header and _CORRELATION.fullmatch(header) else f"corr-{uuid4().hex[:16]}"


def create_app(pipeline: Pipeline | None = None) -> FastAPI:
    """Build the API. With no pipeline given, it wires one from the environment."""
    if pipeline is None:
        pipeline = Pipeline(door=HttpDoorConnector.from_env(), brain=brain_from_name(os.environ.get("BRAIN", "mock")))
    app = FastAPI(title="ClaimSense co-pilot", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(metrics.MetricsMiddleware, service="copilot")
    app.state.pipeline = pipeline
    completed: dict[tuple[str, UUID], RecommendationResponse] = {}

    @app.exception_handler(RequestValidationError)
    async def _validation_failed(_, exc: RequestValidationError) -> JSONResponse:
        return _validation_error(f"request failed validation ({len(exc.errors())} errors)")

    # ------------------------------------------------------------ public: no claim data
    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "brain": pipeline.brain.name}

    @app.get("/metrics")
    async def metrics_route() -> Response:
        body, content_type = metrics.render()
        return Response(body, media_type=content_type)

    @app.get("/")
    async def page() -> FileResponse:
        return FileResponse(STATIC / "index.html", media_type="text/html", headers=PAGE_HEADERS)

    @app.get("/app.js")
    async def page_script() -> FileResponse:
        return FileResponse(STATIC / "app.js", media_type="text/javascript", headers=PAGE_HEADERS)

    @app.get("/app.css")
    async def page_style() -> FileResponse:
        return FileResponse(STATIC / "app.css", media_type="text/css", headers=PAGE_HEADERS)

    # ------------------------------------------------------------ protected: a seat token, checked by the door
    async def refuse(authorization: str | None, claim_id: str, correlation_id: str) -> JSONResponse:
        # Sent to the door only so it refuses and audits the call; nothing runs (D-043).
        return door_error_response(await pipeline.refuse_unauthenticated(authorization, claim_id, correlation_id))


    @app.post("/v1/claims/{claim_id}/recommendation")
    async def recommend(claim_id: str, body: RecommendRequest | None = None,
                        authorization: str | None = Header(default=None),
                        x_correlation_id: str | None = Header(default=None)):
        request = body or RecommendRequest()
        correlation_id = _correlation(x_correlation_id)
        token = _bearer(authorization)
        if token is None:
            return await refuse(authorization, claim_id, correlation_id)
        try:
            key = (claim_id, request.run_id) if request.run_id else None
            if key and key in completed:
                # A cached result never skips the gate: the door re-checks this caller's scope.
                user_id = await pipeline.check_access(token, claim_id, correlation_id)
                pipeline.audit.record(user_id, ACTION, claim_id, "granted", run_id=str(request.run_id), replay=True,
                                      correlation_id=correlation_id)
                return _ok(completed[key], correlation_id, pipeline.brain.name)
            response = await pipeline.recommend(token, claim_id, note=request.note, run_id=request.run_id,
                                                correlation_id=correlation_id)
        except DoorCallError as refused:
            return door_error_response(refused.error)
        # Counted here, from the response, so the pipeline (the model path) is untouched (D-047).
        metrics.VERDICTS.labels(response.verdict_source.value, response.outcome.value).inc()
        if key:
            completed[key] = response
        return _ok(response, correlation_id, pipeline.brain.name)

    @app.post("/v1/claims/{claim_id}/escalation")
    async def escalate(claim_id: str, request: Request, authorization: str | None = Header(default=None),
                       x_correlation_id: str | None = Header(default=None)):
        """Escalate to SIU or a supervisor (D-049): scope-checked and audited by the door, idempotent on
        run_id + target, and it never calls a model. 201 on the first call, 200 on a replay."""
        correlation_id = _correlation(x_correlation_id)
        token = _bearer(authorization)
        if token is None:
            return await refuse(authorization, claim_id, correlation_id)
        raw = await request.body()
        try:
            # The door checks the token when the connection opens, before the body is read, so a bad
            # token is a 401 (audited) whatever the body holds. One tool call; no agent, no model.
            async with pipeline.door.connect(token, correlation_id, claim_id=claim_id) as conn:
                try:
                    body = EscalationRequest.model_validate_json(raw or b"{}")
                except ValidationError as exc:
                    return _validation_error(f"request failed validation ({len(exc.errors())} errors)")
                result = await conn.call("escalate_claim", claim_id=claim_id, escalation=body.model_dump(mode="json"))
        except DoorCallError as refused:
            return door_error_response(refused.error)
        return JSONResponse(status_code=200 if result["idempotent_replay"] else 201, content=result,
                            headers={"X-Correlation-Id": correlation_id})

    @app.get("/v1/claims/{claim_id}/clauses/{clause_id}")
    async def clause(claim_id: str, clause_id: str, authorization: str | None = Header(default=None),
                     x_correlation_id: str | None = Header(default=None)):
        """A cited clause's wording on this claim's form, through the door's scope gate (D-048)."""
        correlation_id = _correlation(x_correlation_id)
        token = _bearer(authorization)
        if token is None:
            return await refuse(authorization, claim_id, correlation_id)
        try:
            async with pipeline.door.connect(token, correlation_id, claim_id=claim_id) as conn:
                result = await conn.call("get_clause", claim_id=claim_id, clause_id=clause_id)
        except DoorCallError as refused:
            return door_error_response(refused.error)
        return JSONResponse(content=result, headers={"X-Correlation-Id": correlation_id})

    return app


def _ok(response: RecommendationResponse, correlation_id: str, brain: str) -> JSONResponse:
    body = response.model_copy(update={"brain": brain})
    return JSONResponse(content=body.model_dump(mode="json"), headers={"X-Correlation-Id": correlation_id})
