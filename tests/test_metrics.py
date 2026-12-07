"""D-047: /metrics on the co-pilot and the door, in the Prometheus text format, with bounded labels."""

from __future__ import annotations

import re

import httpx2
from prometheus_client.parser import text_string_to_metric_families

from claimsense.door import create_app as create_door
from claimsense.door.server import MCP_PATH
from claimsense.mock_brain import Fault, MockBrain
from conftest import ADJ1, ADJ2, APPROVE_CLAIM, Stack

RECOMMEND = "/v1/claims/{claim_id}/recommendation"


def samples(text: str) -> dict[tuple, float]:
    """Every sample in an exposition, keyed by (name, sorted labels)."""
    out = {}
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            out[(sample.name, tuple(sorted(sample.labels.items())))] = sample.value
    return out


def value(text: str, name: str, **labels) -> float:
    return samples(text).get((name, tuple(sorted(labels.items()))), 0.0)


def scrape(run, stack: Stack) -> str:
    response = run(stack.api.get("/metrics"))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    return response.text


def test_the_copilot_counts_requests_by_route_template_and_status(run) -> None:
    stack = Stack()
    before = scrape(run, stack)
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).status_code == 200
    assert run(stack.recommend(APPROVE_CLAIM, ADJ2)).status_code == 403
    after = scrape(run, stack)
    for status in ("200", "403"):
        labels = {"service": "copilot", "route": RECOMMEND, "status": status}
        assert value(after, "http_requests_total", **labels) - value(before, "http_requests_total", **labels) == 1
    # Latency: a histogram by route, for the p95 panel.
    count = {"service": "copilot", "route": RECOMMEND}
    assert value(after, "http_request_duration_seconds_count", **count) \
        - value(before, "http_request_duration_seconds_count", **count) == 2
    assert APPROVE_CLAIM not in after, "a route is its template, never the raw path"


def test_verdicts_are_counted_by_source_and_outcome(run) -> None:
    stack = Stack()
    before = scrape(run, stack)
    assert run(stack.recommend(APPROVE_CLAIM, ADJ1)).json()["outcome"] == "APPROVE"
    broken = Stack(MockBrain(fault=Fault("unavailable", "decision_draft")))
    assert run(broken.recommend(APPROVE_CLAIM, ADJ1)).json()["verdict_source"] == "deterministic_fallback"
    after = scrape(run, stack)
    model = {"source": "model", "outcome": "APPROVE"}
    fallback = {"source": "deterministic_fallback", "outcome": "FLAG"}
    assert value(after, "verdicts_total", **model) - value(before, "verdicts_total", **model) == 1
    assert value(after, "verdicts_total", **fallback) - value(before, "verdicts_total", **fallback) == 1


def test_a_refused_request_is_not_a_verdict(run) -> None:
    stack = Stack()
    before = scrape(run, stack)
    assert run(stack.recommend(APPROVE_CLAIM, ADJ2)).status_code == 403
    after = scrape(run, stack)
    total = lambda text: sum(v for (n, _), v in samples(text).items() if n == "verdicts_total")  # noqa: E731
    assert total(after) == total(before)


def test_door_calls_are_counted_by_tool_and_decision(run) -> None:
    stack = Stack()
    before = scrape(run, stack)
    run(stack.recommend(APPROVE_CLAIM, ADJ1))
    run(stack.recommend(APPROVE_CLAIM, ADJ2))
    after = scrape(run, stack)

    def delta(tool: str, decision: str) -> float:
        return value(after, "door_calls_total", tool=tool, decision=decision) \
            - value(before, "door_calls_total", tool=tool, decision=decision)

    assert delta("get_claim", "allow") == 1 and delta("get_claim", "deny") == 1
    assert delta("submit_draft_recommendation", "allow") == 1
    assert delta("search_clauses", "allow") >= 3


def test_a_refused_callers_method_name_never_becomes_a_label(run) -> None:
    """Without a valid token a caller names any method it likes; only a known tool becomes a label."""
    stack = Stack()

    async def post():
        mcp, app = stack.door.build()
        async with mcp.session_manager.run():
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://door") as c:
                return await c.post(MCP_PATH, json={"jsonrpc": "2.0", "id": 1, "method": "x-attacker-chosen-1"},
                                    headers={"Accept": "application/json, text/event-stream"})

    assert run(post()).status_code == 401
    assert "x-attacker-chosen" not in scrape(run, stack)


def test_the_door_serves_metrics_and_times_its_routes(run) -> None:
    stack = Stack()
    app = create_door(stack.door)

    async def fetch():
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://door") as client:
            await client.get("/health")
            await client.get("/no-such-path")
            return await client.get("/metrics")

    text = run(fetch()).text
    assert value(text, "http_requests_total", service="door", route="/health", status="200") >= 1
    assert value(text, "http_requests_total", service="door", route="unmatched", status="404") >= 1
    assert "/no-such-path" not in text
    assert stack.audit_rows == [], "a scrape is not a door call"


def test_the_exposition_carries_no_claim_seat_or_token(run) -> None:
    stack = Stack()
    run(stack.recommend(APPROVE_CLAIM, ADJ1))
    text = scrape(run, stack)
    assert not re.search(r"CLM-\d{4}-\d{4}|(adj|sup|siu|cs)-\d{3}|csk_", text)
