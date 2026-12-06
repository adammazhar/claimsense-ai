"""Publish the ClaimSense error rate to CloudWatch, once a minute, from the pilot host (D-047, D-048).

It reads the co-pilot's /metrics on 127.0.0.1 and computes the same expression as the Prometheus alarm:

    error rate = (5xx recommendation responses + deterministic-fallback verdicts) / recommendation requests

over the last 5 minutes, then puts three metrics in the ClaimSense namespace:

    Recommendations   requests in the last minute (Count)
    Errors            errors in the last minute (Count)
    ErrorRate5m       the 5-minute error rate (Percent); none when there were no requests

The CloudWatch alarm ClaimSenseErrorRateHigh fires when ErrorRate5m is above 5 for 2 one-minute
datapoints in a row, the CloudWatch form of Prometheus's "above 5% for 2 minutes". With no traffic
there is no datapoint, and the alarm treats missing data as not breaching, so it returns to OK.

Counters reset when the co-pilot restarts. Like Prometheus's rate(), a drop is read as a reset and the
new value as the increase since it. State lives in /var/lib/claimsense/cw-state.json.

Why not the CloudWatch agent's Prometheus scraper: on EC2 it ships samples as embedded-metric logs
and needs a metric-declaration file per metric, and it can't compute a ratio over a window. This file
is about 100 lines, stdlib only, and testable (tests/test_cw_publish.py).

    python3 cw_publish.py              publish one sample (systemd timer)
    python3 cw_publish.py --dry-run    print what would be published
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

NAMESPACE = "ClaimSense"
ROUTE = "/v1/claims/{claim_id}/recommendation"
WINDOW_SECONDS = 300
STATE = Path("/var/lib/claimsense/cw-state.json")
# Greedy to the last brace: the route label itself holds braces ("{claim_id}").
_SAMPLE = re.compile(r'^(?P<name>[a-z_]+)\{(?P<labels>.*)\}\s+(?P<value>[0-9.eE+-]+)$')
_LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


def read_counters(text: str) -> tuple[float, float]:
    """(recommendation requests, errors) from a Prometheus text exposition, cumulative."""
    requests = errors = 0.0
    for line in text.splitlines():
        match = _SAMPLE.match(line.strip())
        if not match:
            continue
        labels = dict(_LABEL.findall(match["labels"]))
        value = float(match["value"])
        if match["name"] == "http_requests_total" and labels.get("route") == ROUTE \
                and labels.get("service", "copilot") == "copilot":
            requests += value
            if labels.get("status", "").startswith("5"):
                errors += value
        elif match["name"] == "verdicts_total" and labels.get("source") == "deterministic_fallback":
            errors += value
    return requests, errors


def advance(state: dict, now: float, requests: float, errors: float) -> tuple[dict, dict]:
    """Fold one scrape into the state. Returns (new state, metrics to publish)."""
    raw = state.get("raw")
    offset = state.get("offset", [0.0, 0.0])
    if raw is not None and (requests < raw[0] or errors < raw[1]):  # the co-pilot restarted
        offset = [offset[0] + raw[0], offset[1] + raw[1]]
    adjusted = [requests + offset[0], errors + offset[1]]
    history = [h for h in state.get("history", []) if now - h[0] <= WINDOW_SECONDS + 90]
    out: dict[str, float] = {}
    if history:
        last = history[-1]
        out["Recommendations"] = max(0.0, adjusted[0] - last[1])
        out["Errors"] = max(0.0, adjusted[1] - last[2])
        # The baseline is the newest sample at least WINDOW_SECONDS old, else the oldest we have.
        older = [h for h in history if now - h[0] >= WINDOW_SECONDS - 5]
        base = older[-1] if older else history[0]
        window_requests = adjusted[0] - base[1]
        if window_requests > 0:
            out["ErrorRate5m"] = round(100.0 * (adjusted[1] - base[2]) / window_requests, 3)
    history.append([now, adjusted[0], adjusted[1]])
    return {"raw": [requests, errors], "offset": offset, "history": history}, out


def publish(metrics: dict[str, float], region: str | None) -> None:
    units = {"Recommendations": "Count", "Errors": "Count", "ErrorRate5m": "Percent"}
    data = [{"MetricName": name, "Value": value, "Unit": units[name], "StorageResolution": 60}
            for name, value in metrics.items()]
    if not data:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
        json.dump(data, handle)
    try:
        command = ["aws", "cloudwatch", "put-metric-data", "--namespace", NAMESPACE,
                   "--metric-data", f"file://{handle.name}"]
        if region:
            command += ["--region", region]
        subprocess.run(command, check=True, timeout=30)
    finally:
        os.unlink(handle.name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--metrics-url", default="http://127.0.0.1:8000/metrics")
    parser.add_argument("--state", type=Path, default=STATE)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        with urllib.request.urlopen(args.metrics_url, timeout=10) as response:  # noqa: S310 (localhost)
            text = response.read().decode("utf-8")
    except OSError as error:
        # The co-pilot is down: no sample. Its 5xx never reached a counter, so say so in the journal; the
        # missing datapoints leave the alarm where it was (missing data is not breaching).
        print(f"cw_publish: co-pilot metrics unreachable: {error}", file=sys.stderr)
        return 1
    state = json.loads(args.state.read_text()) if args.state.exists() else {}
    state, out = advance(state, time.time(), *read_counters(text))
    if args.dry_run:
        print(json.dumps(out))
    else:
        publish(out, os.environ.get("AWS_DEFAULT_REGION"))
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(json.dumps(state))
    print(f"cw_publish: {json.dumps(out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
