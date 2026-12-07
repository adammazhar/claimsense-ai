"""D-048: the CloudWatch publisher computes the same error rate as the Prometheus alarm."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from claimsense.door.server import TOOLS  # noqa: F401 (the package imports cleanly alongside)
from conftest import ADJ1, ADJ2, APPROVE_CLAIM, Stack

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("cw_publish", ROOT / "deploy" / "aws" / "host" / "cw_publish.py")
cw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cw)

ROUTE = "/v1/claims/{claim_id}/recommendation"


def exposition(ok: int, five: int, fallback: int, other_route: int = 0) -> str:
    return "\n".join([
        "# TYPE http_requests_total counter",
        f'http_requests_total{{route="{ROUTE}",service="copilot",status="200"}} {ok}.0',
        f'http_requests_total{{route="{ROUTE}",service="copilot",status="503"}} {five}.0',
        f'http_requests_total{{route="/health",service="copilot",status="200"}} {other_route}.0',
        f'http_requests_total{{route="/mcp",service="door",status="500"}} 9.0',
        "# TYPE verdicts_total counter",
        f'verdicts_total{{outcome="FLAG",source="deterministic_fallback"}} {fallback}.0',
        'verdicts_total{outcome="APPROVE",source="model"} 3.0',
    ])


def test_it_reads_the_same_counters_as_the_alarm() -> None:
    assert cw.read_counters(exposition(ok=10, five=2, fallback=1, other_route=50)) == (12.0, 3.0)


def test_it_reads_the_real_exposition(run) -> None:
    stack = Stack()
    before = cw.read_counters(run(stack.api.get("/metrics")).text)
    run(stack.recommend(APPROVE_CLAIM, ADJ1))
    run(stack.recommend(APPROVE_CLAIM, ADJ2))  # a 403: a request, not an error
    after = cw.read_counters(run(stack.api.get("/metrics")).text)
    assert (after[0] - before[0], after[1] - before[1]) == (2.0, 0.0)


def test_the_rate_is_over_five_minutes_and_needs_traffic() -> None:
    state, out = cw.advance({}, 0, 0, 0)
    assert out == {}, "the first sample is only a baseline"
    t, requests, errors = 0, 0, 0
    for _ in range(5):
        t, requests = t + 60, requests + 20
        state, out = cw.advance(state, t, requests, errors)
    assert out == {"Recommendations": 20, "Errors": 0, "ErrorRate5m": 0.0}
    for _ in range(2):  # a fault: half the requests fail
        t, requests, errors = t + 60, requests + 20, errors + 10
        state, out = cw.advance(state, t, requests, errors)
    assert out["Errors"] == 10 and out["ErrorRate5m"] == 20.0  # 20 errors / 100 requests in the window
    state, out = cw.advance(state, t + 60, requests, errors)
    assert "ErrorRate5m" in out and out["Recommendations"] == 0
    for step in range(2, 8):  # traffic stops: once the window holds none, no rate is published
        state, out = cw.advance(state, t + 60 * step, requests, errors)
    assert "ErrorRate5m" not in out


def test_a_restart_is_read_as_a_counter_reset() -> None:
    state, _ = cw.advance({}, 0, 100, 5)
    state, out = cw.advance(state, 60, 4, 1)  # the co-pilot restarted: 4 and 1 since
    assert (out["Recommendations"], out["Errors"]) == (4, 1)
    state, out = cw.advance(state, 120, 10, 1)
    assert (out["Recommendations"], out["Errors"]) == (6, 0)
