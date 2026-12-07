"""D-049: escalate_claim and POST /v1/claims/{id}/escalation. Scope-checked and audited by the door,
idempotent on run_id + target, no outcome, and never a model call."""

from __future__ import annotations

import pytest

from conftest import ADJ1, ADJ2, APPROVE_CLAIM, CUSTOMER_SERVICE, SIU, SIU_CLAIM, SUPERVISOR, Stack

RUN = "6f0c4b5e-1d1a-4a57-9b7e-3d5c1e2f4a10"


def escalate(run, stack: Stack, user: str | None, claim_id: str = APPROVE_CLAIM, correlation_id: str = "esc",
             **body):
    payload = {"target": "supervisor", "reason": "Repair estimate looks high for the impact.", "run_id": RUN} | body
    headers = stack.auth(user) | {"X-Correlation-Id": correlation_id}
    return run(stack.api.post(f"/v1/claims/{claim_id}/escalation", headers=headers, json=payload))


def rows(stack: Stack, correlation_id: str) -> list[dict]:
    return [r for r in stack.audit_rows if r["correlation_id"] == correlation_id and r["action"] == "escalate_claim"]


def landed(run, stack: Stack, claim_id: str = APPROVE_CLAIM) -> list[dict]:
    return run(stack.backends.cms.get(f"/claims/{claim_id}/escalations")).json()


def test_the_assigned_adjuster_escalates_and_the_door_audits_it(run) -> None:
    stack = Stack()
    response = escalate(run, stack, ADJ1, target="siu")
    assert response.status_code == 201
    body = response.json()
    assert body["idempotent_replay"] is False
    escalation = body["escalation"]
    assert (escalation["claim_id"], escalation["target"], escalation["requested_by"], escalation["status"]) == \
           (APPROVE_CLAIM, "siu", ADJ1, "open")
    assert "outcome" not in escalation, "an escalation decides nothing"
    [row] = rows(stack, "esc")
    assert (row["acting_identity"], row["decision"], row["resource"]) == (ADJ1, "allow", f"claim/{APPROVE_CLAIM}")
    assert len(landed(run, stack)) == 1


def test_it_never_calls_a_model(run) -> None:
    stack = Stack()
    assert escalate(run, stack, ADJ1).status_code == 201
    assert stack.brain.calls == []


def test_a_replay_returns_the_original(run) -> None:
    stack = Stack()
    first = escalate(run, stack, ADJ1, correlation_id="esc-1").json()["escalation"]
    again = escalate(run, stack, ADJ1, correlation_id="esc-2")
    assert again.status_code == 200
    assert again.json() == {"escalation": first, "idempotent_replay": True}
    assert len(landed(run, stack)) == 1
    assert len(rows(stack, "esc-2")) == 1, "a replay is still a call, and still audited"


def test_the_same_run_and_target_with_a_different_reason_is_a_conflict(run) -> None:
    stack = Stack()
    assert escalate(run, stack, ADJ1).status_code == 201
    response = escalate(run, stack, ADJ1, correlation_id="esc-c", reason="Something else.")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "idempotency_conflict"
    assert [r["reason"] for r in rows(stack, "esc-c")] == ["idempotency_conflict"]


def test_another_target_on_the_same_run_is_a_second_escalation(run) -> None:
    stack = Stack()
    assert escalate(run, stack, ADJ1, target="siu").status_code == 201
    assert escalate(run, stack, ADJ1, target="supervisor").status_code == 201
    assert sorted(e["target"] for e in landed(run, stack)) == ["siu", "supervisor"]


@pytest.mark.parametrize("user", [ADJ2, CUSTOMER_SERVICE])
def test_a_seat_outside_the_claims_scope_is_refused_and_audited(run, user: str) -> None:
    stack = Stack()
    response = escalate(run, stack, user, correlation_id="esc-x")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden_scope"
    [row] = rows(stack, "esc-x")
    assert (row["acting_identity"], row["decision"]) == (user, "deny")
    assert landed(run, stack) == []


def test_a_supervisor_may_escalate_any_claim_and_siu_only_referred_ones(run) -> None:
    stack = Stack()
    assert escalate(run, stack, SUPERVISOR).status_code == 201
    assert escalate(run, stack, SIU, claim_id=SIU_CLAIM).status_code == 201
    assert escalate(run, stack, SIU, correlation_id="esc-siu").status_code == 403


def test_no_token_is_401_before_the_body_is_read(run) -> None:
    stack = Stack()
    response = run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/escalation", content=b"not json",
                                  headers={"X-Correlation-Id": "esc-nt"}))
    assert response.status_code == 401
    refused = [r for r in stack.audit_rows if r["correlation_id"] == "esc-nt"]
    # One row per HTTP request the door refused: the MCP client's discovery and its initialize fallback.
    assert refused and {(r["decision"], r["reason"]) for r in refused} == {("deny", "missing_token")}


@pytest.mark.parametrize("body", [{"target": "ceo"}, {"reason": ""}, {"run_id": "not-a-uuid"}])
def test_a_malformed_body_from_a_valid_seat_is_422_and_writes_nothing(run, body: dict) -> None:
    stack = Stack()
    assert escalate(run, stack, ADJ1, **body).status_code == 422
    assert landed(run, stack) == []


def test_the_requesting_seat_comes_from_the_token_never_the_body(run) -> None:
    stack = Stack()
    response = escalate(run, stack, ADJ1, requested_by=SUPERVISOR)
    assert response.status_code == 422, "the request has no requested_by field to forge"
