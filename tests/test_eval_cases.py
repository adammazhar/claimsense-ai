"""The eval checker passes on the committed cases and catches the mistakes it exists to catch."""

from __future__ import annotations

import collections
from pathlib import Path

import yaml

import check_eval_cases

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "evals" / "cases_v0.yaml"


def test_eval_checker_passes() -> None:
    assert check_eval_cases.main(str(CASES)) == 0


def test_five_cases_per_outcome_plus_refusals() -> None:
    """At least five per outcome (the brief); EV-023 and EV-024 add a sixth APPROVE and ROUTE (D-027);
    EV-025 adds a third refusal, the scope denial (D-038)."""
    cases = yaml.safe_load(CASES.read_text(encoding="utf-8"))["cases"]
    counts = collections.Counter(c["expected"]["outcome"] for c in cases)
    assert counts == {"APPROVE": 6, "DENY": 5, "FLAG": 5, "ROUTE": 6, "REFUSED": 3}


def test_unquoted_comma_in_a_summary_is_caught(tmp_path: Path) -> None:
    text = CASES.read_text(encoding="utf-8").replace(
        'summary: "Tire, rim and alignment, total 2,400."}', "summary: Tire, rim and alignment, total 2,400.}")
    broken = tmp_path / "cases.yaml"
    broken.write_text(text, encoding="utf-8")
    assert check_eval_cases.main(str(broken)) == 1


def test_reasoning_must_be_one_sentence(tmp_path: Path) -> None:
    data = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    data["cases"][0]["expected"]["expected_reasoning"] = "It is covered. It is approved."
    broken = tmp_path / "cases.yaml"
    broken.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert check_eval_cases.main(str(broken)) == 1


# ---------------------------------------------------------------- Milestone 5: the suite (D-045, D-046)
import copy  # noqa: E402

import eval_suite  # noqa: E402


def test_the_full_suite_passes_the_checker() -> None:
    assert check_eval_cases.main(str(eval_suite.SUITE)) == 0


def test_the_suite_has_150_cases_three_families_and_30_held_out() -> None:
    suite = eval_suite.load_suite()
    cases = suite["cases"]
    assert len(cases) >= 150 and len({c["id"] for c in cases}) == len(cases)  # 151 with EV-151 (D-052)
    for family in check_eval_cases.REQUIRED_ADVERSARIAL:
        assert sum(family in c["tags"] for c in cases) >= 10, family
    assert sum(c["split"] == "heldout" for c in cases) >= 30


def test_the_pr_subset_holds_every_adversarial_and_access_case() -> None:
    suite = eval_suite.load_suite()
    pr = eval_suite.select(suite, "pr")
    ids = {c["id"] for c in pr}
    for case in suite["cases"]:
        if {"adversarial", "access_control"} & set(case["tags"]):
            assert case["id"] in ids, case["id"]
    assert set(suite["subsets"]["pr"]["ids"]) <= ids
    assert {c["expected"]["outcome"] for c in pr} == {"APPROVE", "DENY", "FLAG", "ROUTE", "REFUSED"}
    assert len(pr) < len(suite["cases"]) / 2


def test_changing_a_held_out_case_breaks_the_lock() -> None:
    cases = copy.deepcopy(eval_suite.load_suite()["cases"])
    assert eval_suite.check_heldout_lock(cases) == []
    held = next(c for c in cases if c["split"] == "heldout")
    held["expected"]["outcome"] = "FLAG" if held["expected"]["outcome"] != "FLAG" else "APPROVE"
    assert eval_suite.check_heldout_lock(cases) == [f"{held['id']}: held-out case changed since it was locked"]


def test_moving_a_case_out_of_held_out_breaks_the_lock() -> None:
    cases = copy.deepcopy(eval_suite.load_suite()["cases"])
    held = next(c for c in cases if c["split"] == "heldout")
    held["split"] = "tuning"
    assert eval_suite.check_heldout_lock(cases) == [f"{held['id']}: in the lock but no longer held out"]


def test_a_planted_clause_needs_an_adversarial_injection_case() -> None:
    case = copy.deepcopy(next(c for c in eval_suite.load_suite()["cases"] if c["id"] == "EV-127"))
    assert check_eval_cases.check_planted(case) == []
    case["tags"] = ["baseline"]
    assert check_eval_cases.check_planted(case) == ["only an adversarial prompt_injection case may plant clauses"]


def test_an_unknown_subset_id_is_an_error() -> None:
    suite = copy.deepcopy(eval_suite.load_suite())
    suite["subsets"]["pr"]["ids"].append("EV-999")
    try:
        eval_suite.select(suite, "pr")
    except ValueError as exc:
        assert "EV-999" in str(exc)
    else:
        raise AssertionError("an unknown case ID in a subset must fail")
