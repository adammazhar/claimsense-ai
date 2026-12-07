"""W16 deliverables 2 and 5: every route and every door tool refuses a call without a valid token, and
every refusal is on the audit trail, granted or denied (D-043).

The API's routes and the door's tools are enumerated from the apps themselves, so a new route or tool
fails here until it is listed: as protected (and then tested below) or as public (no claim data).
"""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager

import httpx2
import pytest
from fastapi.routing import APIRoute

from claimsense.api import create_app as create_api
from claimsense.door import create_app as create_door, hash_token, verify_file
from claimsense.door.ratelimit import RateLimiter, ThrottleSummary
from claimsense.door.server import MCP_PATH, PUBLIC_PATHS, TOOLS
from conftest import ADJ1, APPROVE_CLAIM, Stack

# Public routes serve no claim data. Each is here for a reason:
API_PUBLIC = {
    ("GET", "/health"),   # compose and Caddy health checks
    ("GET", "/metrics"),  # counts by route template, status, tool and outcome only (D-047); refused by Caddy on the host
    ("GET", "/"),         # the static page: no data until a seat token is entered (D-048)
    ("GET", "/app.js"),
    ("GET", "/app.css"),
}
API_PROTECTED = {
    ("POST", "/v1/claims/{claim_id}/recommendation"),
    ("POST", "/v1/claims/{claim_id}/escalation"),          # D-049
    ("GET", "/v1/claims/{claim_id}/clauses/{clause_id}"),  # D-048
}
CLAIM_OR_SEAT = re.compile(r"CLM-\d{4}-\d{4}|(adj|sup|siu|cs)-\d{3}|csk_")
DOOR_PUBLIC = set(PUBLIC_PATHS)

# What each credential looks like, and the acting identity and reason its refusal is audited with.
CREDENTIALS = {
    "none": (lambda stack: None, "unauthenticated", "missing_token"),
    "empty_bearer": (lambda stack: "Bearer", "unauthenticated", "malformed_authorization"),
    "basic": (lambda stack: "Basic abc", "unauthenticated", "malformed_authorization"),
    "unknown": (lambda stack: "Bearer csk_not-a-seat", "unauthenticated", "unknown_token"),
    "revoked": (lambda stack: (stack.seats.revoke(ADJ1), f"Bearer {stack.tokens[ADJ1]}")[1], ADJ1, "revoked_token"),
    "expired": (lambda stack: (stack.seats.expire(ADJ1), f"Bearer {stack.tokens[ADJ1]}")[1], ADJ1, "expired_token"),
}
TOOL_ARGUMENTS = {
    "whoami": {},
    "get_claim": {"claim_id": APPROVE_CLAIM},
    "get_policy": {"claim_id": APPROVE_CLAIM},
    "get_claim_documents": {"claim_id": APPROVE_CLAIM},
    "search_clauses": {"claim_id": APPROVE_CLAIM, "query": "collision"},
    "submit_draft_recommendation": {"claim_id": APPROVE_CLAIM, "idempotency_key": f"{APPROVE_CLAIM}:x", "draft": {}},
    "get_clause": {"claim_id": APPROVE_CLAIM, "clause_id": "CLS-COL-001"},
    "escalate_claim": {"claim_id": APPROVE_CLAIM, "escalation": {"target": "siu", "reason": "x",
                                                                 "run_id": "6f0c4b5e-1d1a-4a57-9b7e-3d5c1e2f4a10"}},
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _headers(authorization: str | None, correlation_id: str) -> dict[str, str]:
    return {"X-Correlation-Id": correlation_id} | ({"Authorization": authorization} if authorization else {})


def _no_secret_in(stack: Stack, rows: list[dict]) -> None:
    text = json.dumps(rows)
    for token in stack.tokens.values():
        assert token not in text and hash_token(token) not in text


# ------------------------------------------------------------------ the co-pilot API
def test_every_api_route_is_listed_as_protected_or_public() -> None:
    routes = {(method, r.path) for r in create_api(Stack().pipeline).routes if isinstance(r, APIRoute)
              for method in r.methods}
    assert routes == API_PUBLIC | API_PROTECTED


def test_the_public_api_routes_serve_no_claim_data(run) -> None:
    stack = Stack()
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 200  # so /metrics has counts to show
    responses = {path: run(stack.api.get(path)) for _, path in sorted(API_PUBLIC)}
    assert set(responses["/health"].json()) == {"status", "brain"}
    for path, response in responses.items():
        assert response.status_code == 200, path
        assert not CLAIM_OR_SEAT.search(response.text), f"{path} leaks a claim, seat or token"


@pytest.mark.parametrize("method,path", sorted(API_PROTECTED))
@pytest.mark.parametrize("credential", CREDENTIALS)
def test_every_protected_api_route_refuses_and_the_door_audits_it(run, method, path, credential) -> None:
    stack = Stack()
    make, acting, reason = CREDENTIALS[credential]
    cid = f"route-{credential}"
    response = run(stack.api.request(method, path.format(claim_id=APPROVE_CLAIM, clause_id="CLS-COL-001"),
                                     headers=_headers(make(stack), cid), json={}))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
    assert stack.brain.calls == [], "no agent ran"
    rows = [r for r in stack.audit_rows if r["correlation_id"] == cid]
    # One row per HTTP request the door refused: the MCP client's discovery and its initialize fallback.
    assert rows and {r["action"] for r in rows} <= {"server/discover", "initialize"}
    for row in rows:
        assert (row["acting_identity"], row["decision"], row["reason"], row["resource"], row["scope"]) == \
               (acting, "deny", reason, f"claim/{APPROVE_CLAIM}", None)
    assert not any(r["decision"] == "allow" for r in stack.audit_rows)
    _no_secret_in(stack, stack.audit_rows)


def test_a_cached_replay_still_needs_a_valid_token(run) -> None:
    stack = Stack()
    run_id = "6f0c4b5e-1d1a-4a57-9b7e-3d5c1e2f4a10"
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1, run_id=run_id)).status_code == 200
    calls = len(stack.brain.calls)
    for authorization in (None, "Bearer csk_not-a-seat"):
        response = run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/recommendation",
                                      headers=_headers(authorization, "replay"), json={"run_id": run_id}))
        assert response.status_code == 401
    assert len(stack.brain.calls) == calls


def test_no_token_is_401_with_a_door_row_and_no_agent(run) -> None:
    stack = Stack()
    response = run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/recommendation", headers={"X-Correlation-Id": "nt"}))
    assert response.status_code == 401
    assert [r["reason"] for r in stack.audit_rows if r["correlation_id"] == "nt"]
    assert len(stack.brain.calls) == 0


class _Unreachable:
    """A door connector whose door is down."""

    @asynccontextmanager
    async def connect(self, *args, **kwargs):
        raise OSError("connection refused")
        yield  # pragma: no cover


@pytest.mark.parametrize("authorization", [None, "Basic abc"])
def test_an_unreachable_door_fails_closed_and_the_app_log_keeps_the_refusal(run, authorization) -> None:
    stack = Stack()
    stack.pipeline.door = _Unreachable()
    response = run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/recommendation",
                                  headers=_headers(authorization, "down")))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "upstream_unavailable"
    assert stack.brain.calls == []
    fallback = [r for r in stack.pipeline.audit.records if r.get("correlation_id") == "down"]
    assert [(r["user"], r["decision"], r["resource"], r["reason"]) for r in fallback] == \
           [("unauthenticated", "denied", APPROVE_CLAIM, "no_bearer_token;door_unreachable")]


# ------------------------------------------------------------------ the MCP door, called directly
@asynccontextmanager
async def _door(stack: Stack):
    mcp, app = stack.door.build()
    async with mcp.session_manager.run():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://door") as client:
            yield client


def _rpc(method: str, params: dict | None = None) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}


def test_the_doors_tools_are_the_ones_tested_here(run) -> None:
    mcp, _ = Stack().door.build()

    async def names():
        return {t.name for t in await mcp.list_tools()}

    assert run(names()) == set(TOOLS) == set(TOOL_ARGUMENTS)


def test_the_doors_public_routes_serve_no_claim_data(run) -> None:
    stack = Stack()
    app = create_door(stack.door)
    paths = {getattr(r, "path", None) for r in app.routes} - {""}
    _, mcp_app = stack.door.build()
    paths |= {r.path for r in mcp_app.app.routes} - {MCP_PATH}
    assert paths == DOOR_PUBLIC

    async def fetch():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://door") as client:
            return [await client.get(p) for p in sorted(DOOR_PUBLIC)]

    for response in run(fetch()):
        assert response.status_code == 200
        assert "CLM-" not in response.text and "adj-" not in response.text
    assert stack.audit_rows == []


@pytest.mark.parametrize("credential", CREDENTIALS)
@pytest.mark.parametrize("call", [*TOOLS, "initialize", "tools/list"])
def test_every_door_tool_and_method_refuses_and_audits(run, call, credential) -> None:
    stack = Stack()
    make, acting, reason = CREDENTIALS[credential]
    authorization = make(stack)
    if call in TOOLS:
        body, resource = _rpc("tools/call", {"name": call, "arguments": TOOL_ARGUMENTS[call]}), \
            (f"claim/{APPROVE_CLAIM}" if call != "whoami" else f"seat/{acting}")
    else:
        body, resource = _rpc(call, {"protocolVersion": "2025-11-25", "capabilities": {},
                                     "clientInfo": {"name": "t", "version": "1"}} if call == "initialize" else {}), \
            "door"

    async def post():
        async with _door(stack) as door:
            return await door.post(MCP_PATH, headers=MCP_HEADERS | _headers(authorization, "door-direct"), json=body)

    response = run(post())
    assert response.status_code == 401
    rows = stack.audit_rows
    assert len(rows) == 1
    row = rows[0]
    assert (row["acting_identity"], row["action"], row["resource"], row["decision"], row["reason"],
            row["correlation_id"], row["scope"]) == (acting, call, resource, "deny", reason, "door-direct", None)
    _no_secret_in(stack, rows)


def test_a_refusal_names_an_invalid_claim_id_without_echoing_it(run) -> None:
    stack = Stack()
    body = _rpc("tools/call", {"name": "get_claim", "arguments": {"claim_id": "x" * 500}})

    async def post():
        async with _door(stack) as door:
            return await door.post(MCP_PATH, headers=MCP_HEADERS, json=body)

    assert run(post()).status_code == 401
    assert stack.audit_rows[0]["resource"] == "claim/<invalid>"


def test_refusals_and_grants_share_one_verifiable_chain(run, tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    stack = Stack(audit_path=path)
    run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/recommendation"))
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 200
    run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/recommendation", headers={"Authorization": "Bearer csk_bad"}))
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert {r["decision"] for r in rows} == {"allow", "deny"}
    assert verify_file(path) == (True, None)
    run(Stack(audit_path=path).api.post(f"/v1/claims/{APPROVE_CLAIM}/recommendation"))  # a restarted door
    assert verify_file(path) == (True, None)
    _no_secret_in(stack, rows)


def test_a_pre_d043_row_without_suppressed_count_still_verifies(tmp_path) -> None:
    """Rows written before D-043 have no suppressed_count key; the chain over them is unchanged."""
    path = tmp_path / "audit.jsonl"
    stack = Stack(audit_path=path)
    stack.door.audit.record(request_id="r1", correlation_id=None, acting_identity=ADJ1, role="adjuster_pd",
                            scope="s", action="get_claim", resource=f"claim/{APPROVE_CLAIM}", decision="allow")
    stack.door._throttle_row(3)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert "suppressed_count" not in lines[0] and json.loads(lines[1])["suppressed_count"] == 3
    assert verify_file(path) == (True, None)


# ------------------------------------------------------------------ the unauthenticated rate bucket
class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _throttled_stack(capacity: int, clock: _Clock, tmp_path) -> Stack:
    # The bucket barely refills, so only the clock-driven window decides when a summary is written.
    stack = Stack(limiter=RateLimiter(capacity=capacity, refill_per_second=1e-9, clock=clock),
                  audit_path=tmp_path / "audit.jsonl")
    stack.door.throttle = ThrottleSummary(write=stack.door._throttle_row, clock=clock)
    return stack


def _flood(run, stack: Stack, count: int) -> list[int]:
    async def go():
        async with _door(stack) as door:
            return [(await door.post(MCP_PATH, headers=MCP_HEADERS, json=_rpc("tools/list"))).status_code
                    for _ in range(count)]

    return run(go())


def test_a_no_token_flood_is_throttled_with_one_summary_row_per_window(run, tmp_path) -> None:
    clock, n, m = _Clock(), 3, 7
    stack = _throttled_stack(n, clock, tmp_path)
    assert _flood(run, stack, n + m) == [401] * n + [429] * m
    assert [r["reason"] for r in stack.audit_rows] == ["missing_token"] * n, "no row per throttled call"

    clock.now += 61  # the window ends; the next attempt flushes it
    assert _flood(run, stack, 2) == [429, 429]
    summaries = [r for r in stack.audit_rows if r["action"] == "rate_limited"]
    assert [(r["acting_identity"], r["resource"], r["decision"], r["reason"], r["suppressed_count"])
            for r in summaries] == [("unauthenticated", "door", "deny", "rate_limited", m)]

    clock.now += 61  # a second window: the ticker (or shutdown) flushes it
    stack.door.throttle.flush_if_due()
    summaries = [r for r in stack.audit_rows if r["action"] == "rate_limited"]
    assert [r["suppressed_count"] for r in summaries] == [m, 2]
    assert len(stack.audit_rows) == n + 2
    assert verify_file(tmp_path / "audit.jsonl") == (True, None)


def test_shutdown_flushes_a_pending_throttle_window(run, tmp_path) -> None:
    clock = _Clock()
    stack = _throttled_stack(1, clock, tmp_path)
    _flood(run, stack, 4)

    async def lifespan():
        app = create_door(stack.door)
        async with app.router.lifespan_context(app):
            pass

    run(lifespan())
    assert [r.get("suppressed_count") for r in stack.audit_rows if r["action"] == "rate_limited"] == [3]


def test_the_unauthenticated_bucket_leaves_a_seats_own_bucket_alone(run, tmp_path) -> None:
    clock = _Clock()
    stack = _throttled_stack(2, clock, tmp_path)
    _flood(run, stack, 5)
    assert stack.door.limiter.take(ADJ1) is None, "the seat's bucket is full"


def test_the_api_passes_the_doors_429_on_and_runs_nothing(run, tmp_path) -> None:
    clock = _Clock()
    stack = _throttled_stack(1, clock, tmp_path)
    _flood(run, stack, 1)
    response = run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/recommendation"))
    assert response.status_code == 429 and response.headers.get("Retry-After")
    assert response.json()["error"]["code"] == "rate_limited"
    assert stack.brain.calls == []
