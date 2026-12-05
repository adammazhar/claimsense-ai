"""The evaluation suite: one manifest, several case files, named subsets and the held-out lock (D-045, D-046).

evals/suite.yaml lists the case files in order. The first file carries the header (thresholds and
staff seats). Later files carry cases, and may add staff. A path that is a plain case file, not a
manifest, loads as a suite of one file, so tests and the blind set keep working.

Subsets:
- full: every case.
- pr: every case tagged adversarial or access_control, plus a fixed stratified slice named by ID
  in the manifest. Code PRs run it on the live model (D-046).

The held-out lock (evals/heldout.lock) holds a SHA-256 of each held-out case as written. A held-out
case that changes without a DECISIONS entry and a new lock fails the checker (D-021, D-045).
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
SUITE = ROOT / "evals" / "suite.yaml"
HELDOUT_LOCK = ROOT / "evals" / "heldout.lock"
SUBSETS = ("full", "pr")


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_suite(path: Path | str = SUITE) -> dict:
    """The merged suite: header values from the first file, every case, all staff, and the subsets."""
    path = Path(path)
    data = _load(path)
    if "files" not in data:  # a plain case file
        return {**data, "files": [path.name], "subsets": {}, "path": str(path)}
    merged: dict = {"cases": [], "staff": [], "files": list(data["files"]), "subsets": data.get("subsets", {}),
                    "version": data.get("version"), "path": str(path)}
    for index, name in enumerate(data["files"]):
        part = _load(path.parent / name)
        if index == 0:
            for key in ("total_loss_threshold", "legacy_fraud_threshold"):
                merged[key] = part[key]
        merged["cases"] += part.get("cases", [])
        merged["staff"] += [s for s in part.get("staff", []) if s not in merged["staff"]]
    return merged


def select(suite: dict, subset: str) -> list[dict]:
    """The cases of one named subset, in suite order."""
    if subset == "full":
        return list(suite["cases"])
    spec = suite.get("subsets", {}).get(subset)
    if spec is None:
        raise ValueError(f"no subset {subset!r} in {suite.get('path')}")
    tags, ids = set(spec.get("tags", [])), set(spec.get("ids", []))
    unknown = ids - {c["id"] for c in suite["cases"]}
    if unknown:
        raise ValueError(f"subset {subset!r} names cases that don't exist: {sorted(unknown)}")
    return [c for c in suite["cases"] if c["id"] in ids or tags & set(c.get("tags", []))]


def _plain(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def case_digest(case: dict) -> str:
    """SHA-256 of a case's content, independent of YAML layout."""
    return hashlib.sha256(json.dumps(_plain(case), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def heldout_digests(cases: list[dict]) -> dict[str, str]:
    return {c["id"]: case_digest(c) for c in cases if c.get("split") == "heldout"}


def check_heldout_lock(cases: list[dict], lock: Path = HELDOUT_LOCK) -> list[str]:
    """Problems with the held-out lock: a held-out case added, removed or changed since it was locked."""
    if not lock.exists():
        return [f"{lock.name} is missing; write it with: python scripts/eval_suite.py --lock"]
    locked = json.loads(lock.read_text(encoding="utf-8"))
    current = heldout_digests(cases)
    problems = [f"{cid}: held-out case changed since it was locked" for cid in sorted(current.keys() & locked.keys())
                if current[cid] != locked[cid]]
    problems += [f"{cid}: held out but not in the lock" for cid in sorted(current.keys() - locked.keys())]
    problems += [f"{cid}: in the lock but no longer held out" for cid in sorted(locked.keys() - current.keys())]
    return problems


def write_heldout_lock(cases: list[dict], lock: Path = HELDOUT_LOCK) -> None:
    lock.write_text(json.dumps(heldout_digests(cases), indent=1, sort_keys=True) + "\n", encoding="utf-8",
                    newline="\n")


if __name__ == "__main__":
    import sys

    suite = load_suite()
    if "--lock" in sys.argv:
        write_heldout_lock(suite["cases"])
        print(f"wrote {HELDOUT_LOCK.relative_to(ROOT)} ({len(heldout_digests(suite['cases']))} held-out cases)")
    for name in SUBSETS:
        print(f"{name}: {len(select(suite, name))} cases")
