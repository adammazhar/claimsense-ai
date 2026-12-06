"""Mock client systems (CMS, PAS, document store), served from data/synthetic/ and the contracts.

They stand in for the client's real systems, so they enforce the contracts instead of trusting them:
every record is validated at load, and errors use the shared ErrorResponse shape.

Compose keeps them on a backend network that only the MCP door joins (D-035). The CMS also filters
claim rows by the acting seat the door passes it, our stand-in for database row-level security: a
claim read or draft write with no acting seat, or one outside the seat's rows, is refused, and fraud
details are stripped for every role but SIU and supervisor. The rule is written here independently of
the door's gate (claimsense.door.scope), so a bug in one isn't silently a bug in both.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..contracts import (
    Claim,
    ClaimAssignment,
    Document,
    DocumentList,
    DraftRecommendationRequest,
    ErrorCode,
    Escalation,
    EscalationRequest,
    ErrorResponse,
    Policy,
)
from ..contracts.idempotency import IdempotencyStore
from ..settings import DATA_DIR


def _load(data_dir: Path, name: str) -> list[dict]:
    return json.loads((data_dir / f"{name}.json").read_text(encoding="utf-8"))


def _error(status: int, code: ErrorCode, message: str, retryable: bool = False) -> JSONResponse:
    body = ErrorResponse(code=code, message=message, request_id=f"req-{uuid4().hex[:12]}", retryable=retryable)
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def _not_found(what: str) -> JSONResponse:
    return _error(404, ErrorCode.NOT_FOUND, f"no such {what}")


def _base_app(title: str) -> FastAPI:
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(RequestValidationError)
    async def _validation_failed(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _error(422, ErrorCode.VALIDATION_FAILED, f"request failed validation ({len(exc.errors())} errors)")

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "service": title}

    return app


_ROW_FORBIDDEN = "the acting seat may not read or write this row"


def _row_visible(user: str | None, role: str | None, claim: Claim, assignment: ClaimAssignment) -> bool:
    """The CMS's row policy. Deny by default; see the module docstring."""
    if not user or not role:
        return False
    if role == "supervisor":
        return True
    if role == "siu":
        return claim.siu_referral is not None
    line = {"adjuster_pd": "physical_damage", "adjuster_bi": "bodily_injury"}.get(role)
    return line is not None and claim.claim_line.value == line and assignment.adjuster_user_id == user


def create_cms_app(data_dir: Path = DATA_DIR) -> FastAPI:
    app = _base_app("mock-cms")
    claims = {r["claim_id"]: Claim.model_validate(r) for r in _load(data_dir, "claims")}
    assignments = {r["claim_id"]: ClaimAssignment.model_validate(r) for r in _load(data_dir, "assignments")}
    store = IdempotencyStore()
    drafts: dict[str, list[dict]] = {}
    app.state.drafts = drafts

    @app.get("/claims/{claim_id}")
    async def get_claim(claim_id: str, x_acting_user: str | None = Header(default=None),
                        x_acting_role: str | None = Header(default=None)):
        claim = claims.get(claim_id)
        if claim is None:
            return _not_found("claim")
        if not _row_visible(x_acting_user, x_acting_role, claim, assignments[claim_id]):
            return _error(403, ErrorCode.FORBIDDEN, _ROW_FORBIDDEN)
        record = claim.model_dump(mode="json")
        if x_acting_role not in ("siu", "supervisor"):
            record.pop("siu_referral", None)
        return record

    @app.get("/claims/{claim_id}/assignment")
    async def get_assignment(claim_id: str):
        assignment = assignments.get(claim_id)
        return assignment.model_dump(mode="json") if assignment else _not_found("claim")

    @app.post("/claims/{claim_id}/recommendations")
    async def post_recommendation(
        claim_id: str, body: DraftRecommendationRequest, idempotency_key: str | None = Header(default=None),
        x_acting_user: str | None = Header(default=None), x_acting_role: str | None = Header(default=None),
    ):
        if claim_id not in claims:
            return _not_found("claim")
        if not _row_visible(x_acting_user, x_acting_role, claims[claim_id], assignments[claim_id]):
            return _error(403, ErrorCode.FORBIDDEN, _ROW_FORBIDDEN)
        result = store.submit(claim_id, idempotency_key, body)
        if result.status == 201:
            drafts.setdefault(claim_id, []).append(body.model_dump(mode="json"))
        return JSONResponse(status_code=result.status, content=result.body.model_dump(mode="json"))

    @app.get("/claims/{claim_id}/recommendations")
    async def list_recommendations(claim_id: str) -> list[dict]:
        """Mock-only: lets the evals and tests confirm what landed in the CMS."""
        return drafts.get(claim_id, [])

    escalations: dict[tuple[str, str, str], Escalation] = {}
    app.state.escalations = escalations

    @app.post("/claims/{claim_id}/escalations")
    async def post_escalation(claim_id: str, body: EscalationRequest,
                              x_acting_user: str | None = Header(default=None),
                              x_acting_role: str | None = Header(default=None)):
        """Escalate to SIU or a supervisor (D-049). The second write; it carries no outcome. The same
        claim, run and target replay the original (200); the same three with a different reason are 409."""
        if claim_id not in claims:
            return _not_found("claim")
        if not _row_visible(x_acting_user, x_acting_role, claims[claim_id], assignments[claim_id]):
            return _error(403, ErrorCode.FORBIDDEN, _ROW_FORBIDDEN)
        key = (claim_id, str(body.run_id), body.target.value)
        if key in escalations:
            earlier = escalations[key]
            if earlier.reason != body.reason or earlier.requested_by != x_acting_user:
                return _error(409, ErrorCode.IDEMPOTENCY_CONFLICT, "this claim, run and target were escalated with a "
                                                       "different reason or by a different seat")
            return JSONResponse(status_code=200, content=earlier.model_dump(mode="json"))
        escalation = Escalation(escalation_id=uuid4(), claim_id=claim_id, target=body.target, reason=body.reason,
                                run_id=body.run_id, requested_by=x_acting_user, created_at=datetime.now(UTC))
        escalations[key] = escalation
        return JSONResponse(status_code=201, content=escalation.model_dump(mode="json"))

    @app.get("/claims/{claim_id}/escalations")
    async def list_escalations(claim_id: str) -> list[dict]:
        """Mock-only: lets the tests confirm what landed in the CMS."""
        return [e.model_dump(mode="json") for (cid, _, _), e in escalations.items() if cid == claim_id]

    return app


def create_pas_app(data_dir: Path = DATA_DIR) -> FastAPI:
    app = _base_app("mock-pas")
    policies = {r["policy_id"]: Policy.model_validate(r) for r in _load(data_dir, "policies")}

    @app.get("/policies/{policy_id}")
    async def get_policy(policy_id: str, as_of: str):
        policy = policies.get(policy_id)
        if policy is None:
            return _not_found("policy")
        record = policy.model_dump(mode="json")
        record["as_of"] = as_of
        record["transactions"] = [t for t in record["transactions"] if t["on"] <= as_of]
        return Policy.model_validate(record).model_dump(mode="json")

    return app


def create_documents_app(data_dir: Path = DATA_DIR) -> FastAPI:
    app = _base_app("mock-documents")
    documents = [Document.model_validate(r) for r in _load(data_dir, "documents")]
    by_id = {d.meta.doc_id: d for d in documents}
    known_claims = {r["claim_id"] for r in _load(data_dir, "claims")}

    @app.get("/claims/{claim_id}/documents")
    async def list_documents(claim_id: str):
        if claim_id not in known_claims:
            return _not_found("claim")
        metas = [d.meta for d in documents if d.meta.claim_id == claim_id]
        return DocumentList(claim_id=claim_id, documents=metas).model_dump(mode="json")

    @app.get("/documents/{doc_id}")
    async def get_document(doc_id: str):
        document = by_id.get(doc_id)
        return document.model_dump(mode="json") if document else _not_found("document")

    return app
