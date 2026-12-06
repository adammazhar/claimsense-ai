"""Drive the co-pilot's /v1 API with real seat tokens, to fill the dashboard and test the alarm (D-047).

Every request goes the full path: the API, the MCP door's token check, scope gate and audit, the
pipeline and the brain the server runs. Each seat asks about its own claims; a share of requests
(--foreign) ask about another seat's claim, so the door refuses them with 403 and the access-denial
panel has something to show.

Cost guard: the brain is the server's choice, not this script's. The script reads /health first and,
if the server runs the live models, refuses to start unless --allow-live is given with a --count, and
prints the estimate (about $0.034 a recommendation) before the first request.

Seat tokens come from SEAT_TOKEN_* lines in --tokens (.env by default). No token is ever printed.
Stdlib only, so it runs on a bare host.

Examples:
    # local stack, mock brain: one request every 2 seconds for 10 minutes
    .\\.venv\\Scripts\\python.exe scripts\\traffic.py --rate 30 --minutes 10
    # the pilot host, mock brain, 40 requests
    .\\.venv\\Scripts\\python.exe scripts\\traffic.py --base https://<host> --tokens tmp\\pilot\\pilot-tokens.env --count 40
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "synthetic"
COST_PER_RECOMMENDATION = 0.034  # D-046's measured average, live brain
LINE_OF_ROLE = {"adjuster_pd": "physical_damage", "adjuster_bi": "bodily_injury"}


def read_tokens(path: Path) -> dict[str, str]:
    """SEAT_TOKEN_ADJ_001=... -> {"adj-001": token}. Values are never printed."""
    tokens = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("SEAT_TOKEN_") and "=" in line:
            key, value = line.split("=", 1)
            user = key.removeprefix("SEAT_TOKEN_").lower().replace("_", "-")
            tokens[user] = value.strip().strip("'\"")
    return tokens


def work_list(tokens: dict[str, str]) -> dict[str, list[str]]:
    """Each adjuster seat with a token -> the claims assigned to it, in its own line (allowed requests)."""
    roles = {s["user_id"]: s["role"] for s in json.loads((DATA / "seats.json").read_text(encoding="utf-8"))}
    owned: dict[str, list[str]] = {}
    for a in json.loads((DATA / "assignments.json").read_text(encoding="utf-8")):
        user = a["adjuster_user_id"]
        if user in tokens and LINE_OF_ROLE.get(roles.get(user, "")) == a["claim_line"]:
            owned.setdefault(user, []).append(a["claim_id"])
    return owned


def get_json(url: str, timeout: float = 10) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 (operator-given URL)
        return json.loads(response.read())


def recommend(base: str, token: str, claim_id: str, correlation_id: str, timeout: float) -> tuple[int, dict | None]:
    request = urllib.request.Request(
        f"{base}/v1/claims/{claim_id}/recommendation", data=b"{}", method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "X-Correlation-Id": correlation_id})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, None
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return 0, None  # no answer at all: counted as an error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://localhost:8000", help="the co-pilot's base URL")
    parser.add_argument("--tokens", type=Path, default=ROOT / ".env", help="file with SEAT_TOKEN_* lines")
    parser.add_argument("--rate", type=float, default=30, help="requests per minute (default 30)")
    parser.add_argument("--minutes", type=float, default=None, help="run this long")
    parser.add_argument("--count", type=int, default=None, help="or stop after this many requests")
    parser.add_argument("--foreign", type=float, default=0.1, help="share of requests for another seat's claim")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=90, help="seconds per request")
    parser.add_argument("--allow-live", action="store_true", help="permit a server running the live models")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args(argv)

    base = args.base.rstrip("/")
    if args.minutes is None and args.count is None:
        parser.error("give --minutes or --count")
    brain = get_json(f"{base}/health").get("brain")
    if brain != "mock":
        if not (args.allow_live and args.count):
            print(f"The server's brain is {brain!r}, which spends real money. Refusing without --allow-live and "
                  "--count. Switch it to the mock (aws_set_brain.ps1 mock, or BRAIN=mock) to drive traffic for free.")
            return 2
        print(f"LIVE brain: up to {args.count} recommendations, estimated ${args.count * COST_PER_RECOMMENDATION:.2f}")

    tokens = read_tokens(args.tokens)
    owned = work_list(tokens)
    if not owned:
        print(f"no adjuster seat tokens in {args.tokens}")
        return 2
    seats = sorted(owned)
    rng = random.Random(args.seed)
    deadline = time.monotonic() + args.minutes * 60 if args.minutes is not None else None
    interval = 60.0 / args.rate
    statuses: Counter = Counter()
    outcomes: Counter = Counter()
    lock = threading.Lock()
    print(f"brain={brain}  seats={len(seats)}  rate={args.rate:g}/min  foreign={args.foreign:.0%}  base={base}")

    def one(n: int) -> None:
        seat = rng.choice(seats)
        if rng.random() < args.foreign:
            other = rng.choice([s for s in seats if s != seat] or seats)
            claim = rng.choice(owned[other])
        else:
            claim = rng.choice(owned[seat])
        status, body = recommend(base, tokens[seat], claim, f"traffic-{n:05d}", args.timeout)
        with lock:
            statuses[status] += 1
            if body:
                outcomes[(body["outcome"], body["verdict_source"])] += 1

    sent = 0
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        try:
            while (deadline is None or time.monotonic() < deadline) and (args.count is None or sent < args.count):
                pool.submit(one, sent)
                sent += 1
                if sent % 25 == 0:
                    with lock:
                        print(f"  {sent} sent  {dict(sorted(statuses.items()))}", flush=True)
                time.sleep(max(0.0, started + sent * interval - time.monotonic()))
        except KeyboardInterrupt:
            print("stopping: waiting for requests in flight")
    print(f"sent {sent} in {time.monotonic() - started:.0f}s")
    print("by status: " + ", ".join(f"{k or 'no answer'}: {v}" for k, v in sorted(statuses.items())))
    print("by outcome: " + ", ".join(f"{o} ({s}): {v}" for (o, s), v in sorted(outcomes.items())))
    if brain != "mock":
        print(f"estimated spend: ${sum(outcomes.values()) * COST_PER_RECOMMENDATION:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
