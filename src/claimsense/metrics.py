"""Prometheus metrics for the co-pilot and the MCP door (D-047).

Both services serve them at GET /metrics in the Prometheus text format. That route is public, like
/health: it carries counts by route template, status, tool and outcome, and never a claim ID, seat,
token or any claim data. On the pilot host, Caddy refuses /metrics from outside, so only Prometheus
and the CloudWatch publisher on the host read it (D-048).

    http_requests_total{service,route,status}           every HTTP request, by route template
    http_request_duration_seconds{service,route}        its latency (histogram; the p95 panel)
    verdicts_total{source,outcome}                      co-pilot: each fresh recommendation, model or fallback
    door_calls_total{tool,decision}                     door: each tool call, allow or deny

Labels are bounded: a route is its template (never the raw path), and a door call that names
something other than a known tool is counted as "other", so a caller can't grow the label set.
The error rate the dashboard and both alarms use is

    (5xx recommendation responses + fallback verdicts) / recommendation requests
"""

from __future__ import annotations

import time

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS = Counter("http_requests", "HTTP requests served, by route template and status.",
                        ["service", "route", "status"])
HTTP_DURATION = Histogram("http_request_duration_seconds", "HTTP request latency, by route template.",
                          ["service", "route"],
                          buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 15, 20, 30, 45, 60, 120))
VERDICTS = Counter("verdicts", "Recommendations returned, by verdict source and outcome.", ["source", "outcome"])
DOOR_CALLS = Counter("door_calls", "MCP door tool calls, by tool and decision.", ["tool", "decision"])

UNMATCHED = "unmatched"


def render() -> tuple[bytes, str]:
    """The exposition body and its content type."""
    return generate_latest(), CONTENT_TYPE_LATEST


def route_of(scope: dict, known: frozenset[str] = frozenset()) -> str:
    """The route template the router matched, or the raw path if it is one of `known`, else 'unmatched'."""
    route = scope.get("route")
    template = getattr(route, "path", None)
    if template:
        return template
    path = scope.get("path", "")
    return path if path in known else UNMATCHED


class MetricsMiddleware:
    """Pure ASGI middleware: counts every HTTP request and times it, by route template and status."""

    def __init__(self, app, service: str, known_paths: tuple[str, ...] = ()) -> None:
        self.app, self.service, self.known = app, service, frozenset(known_paths)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started, status = time.perf_counter(), 500

        async def observed_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, observed_send)
        finally:
            route = route_of(scope, self.known)
            HTTP_REQUESTS.labels(self.service, route, str(status)).inc()
            HTTP_DURATION.labels(self.service, route).observe(time.perf_counter() - started)
