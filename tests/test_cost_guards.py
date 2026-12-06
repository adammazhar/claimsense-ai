"""D-048 cost guards: a per-seat daily cap at the door, and the brain each response names."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from claimsense.door import DailyCap
from conftest import ADJ1, ADJ2, APPROVE_CLAIM, DENY_CLAIM, ROUTE_CLAIM, Stack


class _Now:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def capped_stack(limit: int, now: _Now | None = None) -> Stack:
    stack = Stack()
    stack.door.daily_cap = DailyCap(limit, now=now or _Now(datetime(2026, 12, 5, 12, 0, tzinfo=UTC)))
    return stack


def test_the_cap_counts_one_per_recommendation_and_refuses_past_it(run) -> None:
    stack = capped_stack(2)
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 200
    assert run(stack.recommend(DENY_CLAIM, ADJ1)).status_code == 200
    calls = len(stack.brain.calls)
    response = run(stack.recommend(APPROVE_CLAIM, ADJ1, correlation_id="capped"))
    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "rate_limited" and "00:00 UTC" in error["message"]
    assert int(response.headers["Retry-After"]) == 12 * 3600, "seconds to 00:00 UTC"
    assert len(stack.brain.calls) == calls, "a capped seat runs no model"
    [row] = [r for r in stack.audit_rows if r["correlation_id"] == "capped"]
    assert (row["acting_identity"], row["action"], row["decision"], row["reason"]) == \
           (ADJ1, "get_claim", "deny", "daily_cap")


def test_the_cap_is_per_seat(run) -> None:
    stack = capped_stack(1)
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 200
    assert run(stack.recommend(ROUTE_CLAIM, ADJ2)).status_code == 200
    assert run(stack.recommend(DENY_CLAIM, ADJ1)).status_code == 429


def test_the_cap_resets_at_midnight_utc(run) -> None:
    now = _Now(datetime(2026, 12, 5, 23, 59, tzinfo=UTC))
    stack = capped_stack(1, now)
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 200
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 429
    now.at += timedelta(minutes=2)
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 200


def test_escalations_and_clause_reads_do_not_spend_the_cap(run) -> None:
    stack = capped_stack(1)
    response = run(stack.recommend(APPROVE_CLAIM, ADJ1))
    assert response.status_code == 200
    clause = response.json()["cited_clauses"][0]["clause_id"]
    assert run(stack.api.get(f"/v1/claims/{APPROVE_CLAIM}/clauses/{clause}", headers=stack.auth(ADJ1))) \
        .status_code == 200
    escalation = {"target": "supervisor", "reason": "check", "run_id": response.json()["run_id"]}
    assert run(stack.api.post(f"/v1/claims/{APPROVE_CLAIM}/escalation", headers=stack.auth(ADJ1),
                              json=escalation)).status_code == 201
    assert stack.door.daily_cap.used(ADJ1) == 1


def test_no_cap_unless_configured(monkeypatch) -> None:
    from claimsense.door.server import Door
    assert Door.__dataclass_fields__["daily_cap"].default is None


def test_a_response_names_its_brain(run) -> None:
    stack = Stack()
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).json()["brain"] == "mock"
    assert run(stack.api.get("/health")).json()["brain"] == "mock"
