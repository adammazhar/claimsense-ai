"""A fallback answers when the model can't, and always says it is a fallback (rubric area C)."""

from __future__ import annotations

import pytest

from claimsense.mock_brain import Fault, MockBrain, OpenAIBrain
from claimsense.settings import (
    CLAIM_ASSESSMENT,
    COVERAGE_CHECK,
    DECISION_DRAFT,
    DOCUMENT_INTAKE,
    MAX_SEARCHES_PER_STAGE,
)
from conftest import APPROVE_CLAIM, DENY_CLAIM, ROUTE_CLAIM, Stack

STAGES = [DOCUMENT_INTAKE, COVERAGE_CHECK, CLAIM_ASSESSMENT, DECISION_DRAFT]


def fallback_run(run, claim_id: str, kind: str, stage: str = DECISION_DRAFT, stage_timeout: float = 0.2) -> dict:
    stack = Stack(MockBrain(fault=Fault(kind, stage)), stage_timeout=stage_timeout)
    return run(stack.recommend(claim_id)).json()


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize(("kind", "reason"), [
    ("unavailable", "model_unavailable"), ("timeout", "timeout"), ("invalid", "invalid_output")])
def test_every_failure_at_every_stage_is_labeled(run, kind: str, reason: str, stage: str) -> None:
    response = fallback_run(run, APPROVE_CLAIM, kind, stage)
    assert response["verdict_source"] == "deterministic_fallback"
    assert response["fallback_reason"] == reason
    assert response["fallback_stage"] == stage
    assert response["judgment"] is None
    assert response["reasoning"].startswith("Deterministic fallback, not a model verdict")


def test_a_fallback_records_why_without_leaking_the_message(run) -> None:
    assert fallback_run(run, APPROVE_CLAIM, "invalid")["fallback_error"] == "ModelBehaviorError"
    assert fallback_run(run, APPROVE_CLAIM, "unavailable")["fallback_error"] == "ConnectionError"


def test_a_stage_that_never_stops_searching_falls_back_and_its_tokens_are_counted(run) -> None:
    """Calling the tool after it was withdrawn is a model error: it falls back, and is counted."""
    response = fallback_run(run, APPROVE_CLAIM, "endless_search", CLAIM_ASSESSMENT)
    assert response["fallback_reason"] == "invalid_output"
    assert response["fallback_error"] == "ModelBehaviorError"
    failed = [u for u in response["usage"] if u["stage"] == CLAIM_ASSESSMENT]
    assert failed and failed[0]["requests"] == MAX_SEARCHES_PER_STAGE + 1


@pytest.mark.parametrize("stage", [COVERAGE_CHECK, CLAIM_ASSESSMENT])
def test_a_stage_that_searches_every_turn_still_answers_once_its_budget_is_spent(run, stage: str) -> None:
    """The live failure (D-024): gpt-4o-mini kept searching until the turn limit. The budget withdraws
    the tool, so the model's next turn is its answer and the verdict stays the model's.

    The stage takes about 12 ms. This test is about the turn budget, not time, so it doesn't use the
    0.2 s timeout the timeout tests need: a GC pause late in a full run tripped it (2026-12-05)."""
    response = fallback_run(run, APPROVE_CLAIM, "eager_search", stage, stage_timeout=5.0)
    assert response["verdict_source"] == "model", response.get("fallback_error")
    searched = [u for u in response["usage"] if u["stage"] == stage]
    assert searched[0]["requests"] == MAX_SEARCHES_PER_STAGE + 1


def test_model_verdict_is_labeled_model(run, stack) -> None:
    response = run(stack.recommend(APPROVE_CLAIM)).json()
    assert response["verdict_source"] == "model"
    assert response["fallback_reason"] is None and response["judgment"] is not None


def test_fallback_is_flag_when_only_a_model_could_read_the_file(run) -> None:
    assert fallback_run(run, APPROVE_CLAIM, "unavailable")["outcome"] == "FLAG"


def test_fallback_never_routes_or_approves(run) -> None:
    """Fraud needs reading. A fallback must not pretend it read anything, or approve money."""
    assert fallback_run(run, ROUTE_CLAIM, "unavailable")["outcome"] == "FLAG"
    response = fallback_run(run, APPROVE_CLAIM, "unavailable")
    assert response["outcome"] != "APPROVE" and response["deterministic"]["payable"] is None


def test_fallback_denies_on_the_term_check_and_cites_the_clause(run) -> None:
    response = fallback_run(run, DENY_CLAIM, "unavailable")
    assert response["outcome"] == "DENY"
    assert [c["clause_id"] for c in response["cited_clauses"]] == ["CLS-PER-006"]


def test_fallback_label_lands_in_the_cms(run) -> None:
    async def scenario():
        stack = Stack(MockBrain(fault=Fault("unavailable")))
        await stack.recommend(APPROVE_CLAIM)
        return await stack.drafts(APPROVE_CLAIM)

    draft = run(scenario())[0]
    assert draft["verdict_source"] == "deterministic_fallback"
    assert draft["model_ids"] == []


def test_output_naming_another_claim_falls_back(run) -> None:
    response = fallback_run(run, APPROVE_CLAIM, "foreign_claim")
    assert response["fallback_reason"] == "output_scan_failed"
    assert "CLM-2026-0999" not in str(response)


def test_missing_key_means_model_unavailable_not_a_crash(run, monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    response = run(Stack(OpenAIBrain()).recommend(APPROVE_CLAIM))
    assert response.status_code == 200
    assert response.json()["verdict_source"] == "deterministic_fallback"
    assert response.json()["fallback_reason"] == "model_unavailable"
