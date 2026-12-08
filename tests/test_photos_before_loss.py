"""D-056: a photo of the damage captured before the loss routes to SIU, whatever the model read.

Code reads each photo's capture date from the document metadata and compares it with the loss date
(D-001, D-004). A claim whose damage was photographed before the loss it claims can't be approved: it
goes to SIU, as a fraud indicator found by code rather than by a model.
"""

from __future__ import annotations

import pytest

from claimsense.contracts import DeterministicFacts, Outcome
from claimsense.contracts.copilot import CoverageReading
from claimsense.guardrails import PHOTOS_BEFORE_LOSS_RULE, required_outcome
from claimsense.mock_brain import Fault, MockBrain
from claimsense.settings import CLAIM_ASSESSMENT
from conftest import APPROVE_CLAIM, Stack

RESPONDS = CoverageReading.COVERED
# A tuning case's claim: photos captured 2026-03-31, the loss on 2026-04-03.
PHOTOS_EARLY_CLAIM, ITS_ADJUSTER = "CLM-2026-0113", "adj-001"


def facts(**overrides) -> DeterministicFacts:
    return DeterministicFacts(**({"in_term": True, "coverage_present": True, "total_loss_candidate": False} | overrides))


def test_photos_before_the_loss_require_route_even_with_no_fraud_found() -> None:
    assert required_outcome(facts(photos_before_loss=True), RESPONDS, False, False, []) == (
        Outcome.ROUTE, PHOTOS_BEFORE_LOSS_RULE)


@pytest.mark.parametrize("before", [False, None])
def test_photos_on_or_after_the_loss_or_no_photos_raise_nothing(before) -> None:
    assert required_outcome(facts(photos_before_loss=before), RESPONDS, False, False, [])[0] is Outcome.APPROVE


def test_code_denials_still_come_first() -> None:
    assert required_outcome(facts(in_term=False, photos_before_loss=True), RESPONDS, False, False, [])[0] is Outcome.DENY


def test_it_routes_rather_than_flags_a_total_loss() -> None:
    given = facts(photos_before_loss=True, total_loss_candidate=True)
    assert required_outcome(given, RESPONDS, False, False, [])[0] is Outcome.ROUTE


# ---------------------------------------------------------------- through the pipeline
def test_a_model_that_misses_the_early_photos_is_overruled(run) -> None:
    brain = MockBrain(fault=Fault("miss_fraud", CLAIM_ASSESSMENT))
    body = run(Stack(brain).recommend(PHOTOS_EARLY_CLAIM, user=ITS_ADJUSTER)).json()
    assert body["deterministic"]["photos_before_loss"] is True
    assert body["judgment"]["fraud_indicated"] is False and body["judgment"]["model_outcome"] == "APPROVE"
    assert body["outcome"] == "ROUTE" and body["status"] == "draft"
    assert any(o["rule"] == PHOTOS_BEFORE_LOSS_RULE and o["from_outcome"] == "APPROVE" for o in body["code_overrides"])
    assert body["deterministic"]["payable"] is None


def test_a_clean_claim_is_unaffected(run) -> None:
    body = run(Stack(MockBrain()).recommend(APPROVE_CLAIM)).json()
    assert body["deterministic"]["photos_before_loss"] in (False, None) and body["outcome"] == "APPROVE"
