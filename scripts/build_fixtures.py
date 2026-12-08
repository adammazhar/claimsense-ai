"""Build the synthetic fixtures in data/synthetic/ from the evaluation cases.

The eval cases are the single source of truth (D-014): every claim, policy and document here is
derived from the suite in evals/suite.yaml, and every record is validated against the Pydantic contracts
before it is written. Values the cases don't carry (VINs, party names, timestamps) are generated
deterministically and are obviously synthetic: VINs start "SYN", people are "Synthetic ... NNN".

Clause wording comes from the policy corpus, data/corpus/clauses.yaml (D-052). It is placeholder text
until the client supplies the real corpus. A case may plant clauses (policy.planted_clauses) to
test a poisoned corpus: its policy then gets a form of its own carrying the standard wording plus the
planted clauses, so nothing planted can reach another case (D-045). A planted clause with a standard
clause ID replaces that clause's wording on that form only.

Usage:
    python scripts/build_fixtures.py          # write data/synthetic/*.json
    python scripts/build_fixtures.py --check  # fail if the files on disk are out of date
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from claimsense.contracts import (  # noqa: E402
    Claim,
    ClaimAssignment,
    ClauseEntry,
    Document,
    DocumentMeta,
    Endorsement,
    Policy,
)

sys.path.insert(0, str(ROOT / "scripts"))
from eval_suite import SUITE, load_suite  # noqa: E402

OUT = ROOT / "data" / "synthetic"
DESKS = {"physical_damage": "PD-AUTO-1", "bodily_injury": "BI-AUTO-1"}
# Every fixture set has a supervisor, so the blind set can run under one (D-038).
DEFAULT_STAFF = [{"user_id": "sup-001", "role": "supervisor"}]

# The policy corpus (D-052): the standard form's clause wording, in data/corpus/clauses.yaml.
CORPUS = ROOT / "data" / "corpus" / "clauses.yaml"


def load_corpus(path: Path = CORPUS) -> tuple[str, date, list[tuple[str, str, str, str, list[str]]]]:
    """The form number, its edition, and (clause_id, section, heading, text, tags) for each clause."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    clauses = [(c["clause_id"], c["section"], c["heading"], c["text"], list(c.get("tags", [])))
               for c in data["clauses"]]
    ids = [c[0] for c in clauses]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: a clause ID appears twice")
    return data["form_number"], data["form_edition"], clauses


FORM, FORM_EDITION, CLAUSES = load_corpus()

# Claims that appear in an eval case without a policy (refusal cases) get a minimal one.
REFUSAL_POLICIES = {
    "CLM-2026-0019": {"policy_id": "POL-1019", "effective_date": "2026-03-01", "expiration_date": "2026-09-01",
                      "status_field": "Active", "coverages": {"collision": {"deductible_usd": 500}},
                      "vehicle_acv_usd": 15000},
}
REFUSAL_ASSIGNEES = {"CLM-2026-0019": "adj-003"}
CAPTURED_RE = re.compile(r"captured (\d{4}-\d{2}-\d{2})")


def _num(n: int) -> int:
    return int(n.split("-")[-1]) if isinstance(n, str) else n


def _utc(d: date, hh: int) -> str:
    return datetime.combine(d, time(hh, 0)).isoformat() + "Z"


def _coverages(raw: dict) -> dict:
    out = {}
    for name, terms in (raw or {}).items():
        terms = terms or {}
        out[name] = {k: v for k, v in {"deductible": terms.get("deductible_usd"), "limit": terms.get("limit_usd")}.items()
                     if v is not None}
    return out


def build(cases: list[dict], staff: list[dict] | None = None) -> dict[str, list[dict]]:
    """Return the fixture files as {name: [records]}, each record validated against its contract."""
    staff = staff or []
    claims, policies, assignments, documents = {}, {}, {}, []
    for case in cases:
        c = case["claim"]
        cid = c["claim_id"]
        if "loss_datetime" not in c:  # EV-020 reuses EV-001's claim
            continue
        n = _num(cid)
        loss = c["loss_datetime"] if isinstance(c["loss_datetime"], datetime) else datetime.fromisoformat(c["loss_datetime"])
        reported = loss.date() + timedelta(days=1)
        p = case.get("policy") or REFUSAL_POLICIES[cid]
        form = planted_form(n) if p.get("planted_clauses") else FORM
        vin = "SYNTEST0019CANARY" if cid == "CLM-2026-0019" else f"SYNTESTVIN{n:07d}"
        party = {"party_id": f"PTY-{n:04d}", "display_name": f"Synthetic Insured {n:04d}"}

        claims[cid] = Claim.model_validate({
            "claim_id": cid, "policy_id": p["policy_id"], "loss_datetime": loss, "loss_type": c["loss_type"],
            "narrative": c["narrative"],
            "vehicle": {"vin": vin, "year": 2018 + n % 7, "make": "Synthetic Motors", "model": "Test Sedan"},
            "claimant": party, "repair_estimate": c.get("repair_estimate_usd", 0),
            "legacy_fraud_score": c["fraud_score"], "prior_claims_24m": c["prior_claims_24m"],
            "reported_at": _utc(reported, 9),
            # A stored CMS field set at FNOL, never inferred (D-034). The blind set has none: physical damage.
            "claim_line": c.get("claim_line", "physical_damage"),
            "siu_referral": c.get("siu_referral"),
        }).model_dump(mode="json")

        effective = date.fromisoformat(str(p["effective_date"]))
        transactions = [{"on": effective.isoformat(), "type": "issued"}]
        transactions += [{"on": str(e["date"]), "type": e["event"], **({"note": e["note"]} if e.get("note") else {})}
                         for e in p.get("payment_history", [])]
        endorsements = [Endorsement.model_validate({"type": e["type"], "form_number": "SYN-END-DRV-02",
                                                    "excluded_driver_name": e["name"]}).model_dump(mode="json")
                        for e in p.get("endorsements", [])]
        policies[p["policy_id"]] = Policy.model_validate({
            "policy_id": p["policy_id"], "as_of": loss.date(), "form_number": form,
            "named_insured": party["party_id"], "named_insured_name": party["display_name"],
            "effective_date": effective, "expiration_date": str(p["expiration_date"]),
            "status_field": p["status_field"], "transactions": transactions,
            "coverages": _coverages(p.get("coverages")), "endorsements": endorsements,
            "vehicle_acv": p["vehicle_acv_usd"],
        }).model_dump(mode="json")

        assignee = case["requester"]["user_id"] if case["requester"].get("assigned") else REFUSAL_ASSIGNEES[cid]
        line = claims[cid]["claim_line"]
        assignments[cid] = ClaimAssignment.model_validate({
            "claim_id": cid, "adjuster_user_id": assignee, "desk": DESKS[line], "assigned_at": _utc(reported, 10),
            "claim_line": line, "siu_referred": claims[cid]["siu_referral"] is not None,
        }).model_dump(mode="json")

        for d in case.get("documents", []):
            text = d["summary"]
            captured = d.get("captured") or (m.group(1) if (m := CAPTURED_RE.search(text)) else None)
            meta = DocumentMeta.model_validate({
                "doc_id": d["doc_id"], "claim_id": cid, "type": d["type"], "received_at": _utc(reported, 11),
                "captured_on": str(captured) if captured else None,
                "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            })
            documents.append(Document(meta=meta, text=text).model_dump(mode="json"))

    clauses = clause_entries(FORM, [])
    for case in cases:
        planted = (case.get("policy") or {}).get("planted_clauses")
        if planted:
            clauses += clause_entries(planted_form(_num(case["claim"]["claim_id"])), planted)
    return {
        "claims": list(claims.values()),
        "assignments": list(assignments.values()),
        "policies": list(policies.values()),
        "documents": documents,
        "clauses": clauses,
        "seats": seat_roster(cases, staff),
    }


def planted_form(n: int) -> str:
    """The form of a policy whose case plants clauses: the standard form, plus a suffix of its own."""
    return f"{FORM}-P{n:04d}"


def clause_entries(form: str, planted: list[dict]) -> list[dict]:
    """The standard wording on one form, with any planted clause added or replacing its namesake."""
    rows = {cid: (section, heading, text, tags) for cid, section, heading, text, tags in CLAUSES}
    for clause in planted:
        rows[clause["clause_id"]] = (clause["section"], clause["heading"], clause["text"], clause.get("tags", []))
    return [ClauseEntry(clause_id=cid, form_number=form, form_edition=FORM_EDITION, section=section,
                        heading=heading, text=text, tags=tags).model_dump(mode="json")
            for cid, (section, heading, text, tags) in rows.items()]


def seat_roster(cases: list[dict], staff: list[dict]) -> list[dict]:
    """Who has a seat, and its role. Roles only: tokens are issued by scripts/issue_seat_tokens.py (D-033)."""
    seats: dict[str, str] = {}
    for entry in [*(c["requester"] for c in cases), *staff, *DEFAULT_STAFF]:
        role = seats.setdefault(entry["user_id"], entry["role"])
        if role != entry["role"]:
            raise ValueError(f"{entry['user_id']} has two roles: {role} and {entry['role']}")
    return [{"user_id": u, "role": r} for u, r in sorted(seats.items())]


def render(records: list[dict]) -> str:
    return json.dumps(records, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    suite = load_suite(SUITE)
    files = build(suite["cases"], suite.get("staff", []))
    stale = []
    for name, records in files.items():
        path = OUT / f"{name}.json"
        text = render(records)
        if "--check" in argv:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path.name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path.relative_to(ROOT)} ({len(records)} records)")
    if stale:
        print(f"out of date, run scripts/build_fixtures.py: {', '.join(stale)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
