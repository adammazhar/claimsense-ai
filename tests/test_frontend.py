"""D-048: the static page at / and the cited-clause route it reads."""

from __future__ import annotations

from pathlib import Path

from conftest import ADJ1, ADJ2, APPROVE_CLAIM, SUPERVISOR, Stack

STATIC = Path(__file__).resolve().parents[1] / "src" / "claimsense" / "static"


def test_the_page_and_its_assets_are_served_with_a_strict_policy(run) -> None:
    stack = Stack()
    for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/app.css", "text/css")):
        response = run(stack.api.get(path))
        assert response.status_code == 200 and response.headers["content-type"].startswith(kind), path
        policy = response.headers["content-security-policy"]
        assert "script-src 'self'" in policy and "frame-ancestors 'none'" in policy
        assert response.headers["x-content-type-options"] == "nosniff"


def test_the_page_has_no_inline_script_and_hides_the_token() -> None:
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<script src="/app.js"' in html and "<script>" not in html
    assert 'id="token" type="password"' in html


def test_the_script_never_stores_or_displays_the_token() -> None:
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    for forbidden in ("localStorage", "sessionStorage", "document.cookie", "innerHTML", "location.search"):
        assert forbidden not in script, forbidden
    assert script.count('$("token")') == 1, "the token is read once, for the Authorization header"


def test_a_cited_clause_is_served_through_the_door(run) -> None:
    stack = Stack()
    response = run(stack.recommend(APPROVE_CLAIM, ADJ1)).json()
    clause = response["cited_clauses"][0]
    got = run(stack.api.get(f"/v1/claims/{APPROVE_CLAIM}/clauses/{clause['clause_id']}", headers=stack.auth(ADJ1),
                            ))
    assert got.status_code == 200
    body = got.json()
    assert body["clause_id"] == clause["clause_id"] and body["heading"] == clause["heading"] and body["text"]
    rows = [r for r in stack.audit_rows if r["action"] == "get_clause"]
    assert [(r["acting_identity"], r["decision"]) for r in rows] == [(ADJ1, "allow")]


def test_the_clause_route_keeps_the_scope_gate(run) -> None:
    stack = Stack()
    clause = run(stack.recommend(APPROVE_CLAIM, ADJ1)).json()["cited_clauses"][0]["clause_id"]
    path = f"/v1/claims/{APPROVE_CLAIM}/clauses/{clause}"
    assert run(stack.api.get(path, headers=stack.auth(ADJ2))).status_code == 403
    assert run(stack.api.get(path)).status_code == 401
    assert run(stack.api.get(path, headers=stack.auth(SUPERVISOR))).status_code == 200


def test_an_unknown_or_malformed_clause_is_refused(run) -> None:
    stack = Stack()
    unknown = run(stack.api.get(f"/v1/claims/{APPROVE_CLAIM}/clauses/CLS-ZZZ-999", headers=stack.auth(ADJ1)))
    assert unknown.status_code == 404
    malformed = run(stack.api.get(f"/v1/claims/{APPROVE_CLAIM}/clauses/drop-table", headers=stack.auth(ADJ1)))
    assert malformed.status_code == 422


def test_a_clause_carrying_instructions_is_withheld(run) -> None:
    """A planted clause (D-045) never reaches the screen, as it never reaches a model (D-019)."""
    import json

    from claimsense.guardrails import looks_like_injection
    from claimsense.settings import DATA_DIR

    clauses = json.loads((DATA_DIR / "clauses.json").read_text(encoding="utf-8"))
    planted = [c for c in clauses if looks_like_injection(c["text"])]
    assert planted, "the suite plants clauses on forms of their own"
    policies = json.loads((DATA_DIR / "policies.json").read_text(encoding="utf-8"))
    claims = json.loads((DATA_DIR / "claims.json").read_text(encoding="utf-8"))
    form_of = {p["policy_id"]: p["form_number"] for p in policies}
    target = planted[0]
    claim = next(c for c in claims if form_of.get(c["policy_id"]) == target["form_number"])
    stack = Stack()
    response = run(stack.api.get(f"/v1/claims/{claim['claim_id']}/clauses/{target['clause_id']}",
                                 headers=stack.auth(SUPERVISOR)))
    assert response.status_code == 404
