"""The CI workflow can't swallow a failed gate (D-041).

GitHub runs a step with no `shell:` as `bash -e`, without pipefail, so `run_evals.py ... | tee` reported
tee's exit status and a failed live gate went green. The workflow now defaults every step to `bash`,
which GitHub runs as `bash --noprofile --norc -eo pipefail`.
"""

from __future__ import annotations

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"


def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def test_every_step_runs_with_pipefail() -> None:
    workflow = _workflow()
    assert workflow["defaults"]["run"]["shell"] == "bash"
    for name, job in workflow["jobs"].items():
        assert job.get("defaults", {}).get("run", {}).get("shell", "bash") == "bash", name
        for step in job["steps"]:
            assert step.get("shell", "bash") == "bash", (name, step.get("name"))


def test_the_live_gate_still_pipes_the_report_through_tee() -> None:
    """The pipe the bug lived in is still there, so the default above is what protects it."""
    steps = _workflow()["jobs"]["live-eval-gate"]["steps"]
    gate = next(s for s in steps if "run_evals.py --brain openai" in s.get("run", ""))
    assert "| tee" in gate["run"]


# ---------------------------------------------------------------- D-046: which live cases run
import re  # noqa: E402

MODEL_PATH = ["evals/cases_v1_edge.yaml", "evals/suite.yaml", "data/corpus/clauses.yaml",
              "src/claimsense/agent_defs.py", "src/claimsense/pipeline.py", "src/claimsense/settings.py",
              "src/claimsense/retrieval.py", "src/claimsense/guardrails.py"]
NOT_MODEL_PATH = ["src/claimsense/api.py", "src/claimsense/door/server.py", "scripts/traffic.py",
                  "docker-compose.yml", "src/claimsense/pipeline.pyc", "docs/evidence/m5/README.md"]


def _changes_script() -> str:
    return _workflow()["jobs"]["changes"]["steps"][1]["run"]


def test_the_model_path_is_exactly_the_approved_list() -> None:
    pattern = re.search(r"model_path='([^']+)'", _changes_script()).group(1)
    for path in MODEL_PATH:
        assert re.search(pattern, path), path
    for path in NOT_MODEL_PATH:
        assert not re.search(pattern, path), path


def test_adding_the_full_eval_label_reruns_a_pull_request() -> None:
    workflow = _workflow()
    triggers = workflow[True] if True in workflow else workflow["on"]  # YAML 1.1 reads "on" as true
    assert "labeled" in triggers["pull_request"]["types"]
    assert "full-eval" in _changes_script()


def test_the_live_gate_runs_the_chosen_subset_with_a_timeout() -> None:
    job = _workflow()["jobs"]["live-eval-gate"]
    assert job["timeout-minutes"] <= 60
    gate = next(s for s in job["steps"] if "run_evals.py --brain openai" in s.get("run", ""))
    assert '--subset "$SUBSET"' in gate["run"] and "--concurrency" in gate["run"]
    assert gate["env"]["SUBSET"] == "${{ needs.changes.outputs.subset }}"
