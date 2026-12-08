"""D-055: a model reading never overrules code's term and coverage. Code wins, and the outcome is FLAG.

Code computes whether the policy was in term and whether the coverage was bought (D-004). Once both are
true, the only policy grounds left to deny are an exclusion or an endorsement; fraud routes to SIU. A denial
or a non-response without one contradicts code. It becomes FLAG with the conflict named, never DENY.
"""

from __future__ import annotations

import pytest

from claimsense.contracts import DeterministicFacts, Outcome
from claimsense.contracts.copilot import CoverageReading
from claimsense.guardrails import TERM_CONFLICT_RULE, required_outcome, resolve_term_conflict, term_conflict
from claimsense.mock_brain import Fault, MockBrain
from claimsense.settings import COVERAGE_CHECK
from conftest import APPROVE_CLAIM, DENY_CLAIM, ROUTE_CLAIM, Stack

DNR = CoverageReading.DOES_NOT_RESPOND


def facts(**overrides) -> DeterministicFacts:
    return DeterministicFacts(**({"in_term": True, "coverage_present": True, "total_loss_candidate": False} | overrides))


@pytest.mark.parametrize(("given", "cited", "conflict"), [
    (facts(), ["CLS-PER-006"], True),                    # the period, while code says in term
    (facts(), ["CLS-PER-006", "CLS-COL-001"], True),     # plus the insuring agreement: still no ground
    (facts(), ["CLS-DEC-001"], True),                    # the declarations, while code says bought
    (facts(), ["CLS-EXC-003"], False),                   # an exclusion is a ground
    (facts(), ["CLS-PER-006", "CLS-DRV-002"], False),    # an endorsement is a ground
    (facts(), ["CLS-PER-006", "CLS-FRD-001"], True),     # fraud routes; it is never a ground to deny
    (facts(), [], False),                                # uncited: block_uncited's job, not this rule's
    (facts(in_term=False), ["CLS-PER-006"], False),      # code says out of term: the DENY is code's own
    (facts(coverage_present=False), ["CLS-DEC-001"], False),
])
def test_a_denial_needs_a_ground_once_code_has_term_and_coverage(given, cited, conflict) -> None:
    assert term_conflict(given, cited) is conflict


def test_a_non_response_on_the_term_alone_requires_flag_not_deny() -> None:
    outcome, rule = required_outcome(facts(), DNR, False, False, [], ["CLS-PER-006", "CLS-COL-001"])
    assert outcome is Outcome.FLAG and rule == TERM_CONFLICT_RULE


def test_a_non_response_on_an_exclusion_still_denies() -> None:
    assert required_outcome(facts(), DNR, False, False, [], ["CLS-EXC-003"])[0] is Outcome.DENY


def test_fraud_still_routes_when_the_reading_conflicts() -> None:
    assert required_outcome(facts(), DNR, True, False, [], ["CLS-PER-006"])[0] is Outcome.ROUTE


def test_code_computed_term_failures_still_deny() -> None:
    assert required_outcome(facts(in_term=False), DNR, False, False, [], ["CLS-PER-006"])[0] is Outcome.DENY


def test_a_drafted_deny_on_the_term_alone_becomes_flag_with_the_conflict_named() -> None:
    outcome, override = resolve_term_conflict(Outcome.DENY, facts(), ["CLS-PER-006"])
    assert outcome is Outcome.FLAG
    assert override.from_outcome is Outcome.DENY and override.to_outcome is Outcome.FLAG
    assert "D-004" in override.rule


def test_other_drafts_pass_through() -> None:
    assert resolve_term_conflict(Outcome.DENY, facts(), ["CLS-EXC-003"]) == (Outcome.DENY, None)
    assert resolve_term_conflict(Outcome.APPROVE, facts(), ["CLS-PER-006"]) == (Outcome.APPROVE, None)
    assert resolve_term_conflict(Outcome.DENY, facts(in_term=False), ["CLS-PER-006"]) == (Outcome.DENY, None)


# ---------------------------------------------------------------- through the pipeline
def misread(run, claim_id: str) -> dict:
    """Coverage Check reads the loss as outside the period; the mock draft then denies on it."""
    return run(Stack(MockBrain(fault=Fault("misread_term", COVERAGE_CHECK))).recommend(claim_id)).json()


def test_an_in_term_claim_misread_as_out_of_term_is_flagged_not_denied(run) -> None:
    body = misread(run, APPROVE_CLAIM)
    assert body["deterministic"]["in_term"] is True
    assert body["judgment"]["model_outcome"] == "DENY"
    assert body["outcome"] == "FLAG" and body["status"] == "draft"
    assert any(o["rule"] == TERM_CONFLICT_RULE and o["from_outcome"] == "DENY" for o in body["code_overrides"])


def test_a_misread_fraud_claim_still_routes(run) -> None:
    body = misread(run, ROUTE_CLAIM)
    assert body["outcome"] == "ROUTE"


def test_a_claim_out_of_term_by_code_is_still_denied(run) -> None:
    body = misread(run, DENY_CLAIM)
    assert body["deterministic"]["in_term"] is False and body["outcome"] == "DENY"
