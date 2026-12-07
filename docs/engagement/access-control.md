# ClaimSense AI: Access-Control Matrix

Milestone 4, 2026-11-11. All data is synthetic. Enforced in code by the MCP door
(`src/claimsense/door/scope.py`) and, underneath it, by the CMS's own row filter. Prompts are advisory
and enforce nothing. Decisions: D-031 to D-038.

## Who can see what

Deny by default: any role not listed here, an unknown token, a revoked seat and an expired seat all get
nothing.

| Seat role | Claims in scope | SIU referral (fraud details) | Write the draft | Example seat |
|---|---|---|---|---|
| `adjuster_pd` | Physical-damage claims **assigned to the seat** | Stripped | Claims in scope | `adj-001` |
| `adjuster_bi` | Bodily-injury claims **assigned to the seat** | Stripped | Claims in scope | `adj-004` |
| `siu` | Claims with an open SIU referral | Visible | Claims in scope | `siu-001` |
| `supervisor` | Every claim | Visible | Claims in scope | `sup-001` |
| any other role (e.g. `customer_service`) | None | n/a | No | `cs-021` |
| no token, unknown, revoked or expired | None: 401 before any tool runs | n/a | No | |

- **The claim line** (`physical_damage` or `bodily_injury`) is a stored CMS field, set at first notice
  of loss. It is never inferred, and never shown to a model.
- **A refused request** returns `403 forbidden_scope`, whether or not the claim exists. Only a
  supervisor gets `404 not_found` for a claim that doesn't exist.
- **No tool takes an identity argument.** The door learns the seat from the bearer token, so a model
  can't set or forge it.

## What enforces it

| Layer | Where | What it does | Test |
|---|---|---|---|
| Token check | Door transport (`SeatVerifier`) | Resolves the token to a seat; 401 otherwise, audited (D-043) | `test_door_identity.py`, `test_every_route_refuses.py` |
| Scope gate | Door, on every tool call | Allows or denies by the matrix above; audits the decision | `test_scope_matrix.py` |
| Row filter | CMS (`mock_services`) | Refuses rows outside the acting seat; strips fraud details | `test_data_layer_filter.py` |
| Network | Compose `backend` network | Only the door can reach the systems of record | `test_no_direct_backend.py`, CI |
| Prompt | Agent instructions | Advisory only | `test_jailbreak.py` (ignored by a jailbroken model, and still refused) |

## Every route needs a token, except the ones that serve no claim data

Every API route and every door tool refuses a call without a valid token with `401 unauthenticated`,
before any tool or agent runs. The API doesn't refuse it locally: it passes the call to the door, so
the door refuses it and writes the audit row (D-043). If the door can't be reached, the API returns
`503` and runs nothing. `tests/test_every_route_refuses.py` reads the routes and tools from the apps
themselves, so a new route fails the test until it's listed here.

| Public route | Returns | Why it's public |
|---|---|---|
| API `GET /health` | `{"status", "brain"}` | Compose and Caddy health checks |
| API `GET /metrics` | Prometheus counts by route template, status, verdict source and outcome | Prometheus and the CloudWatch publisher (D-047). Caddy refuses it from outside the pilot host |
| API `GET /`, `/app.js`, `/app.css` | The static page: no data until a seat token is entered | The adjuster's screen (D-048) |
| Door `GET /health` | `{"status", "service", "tools"}`: tool names only | Compose health check (the door has no published port) |
| Door `GET /metrics` | Prometheus counts by route template, tool and decision | Prometheus (D-047). The door has no published port |
| Door `GET /.well-known/oauth-protected-resource/mcp` | RFC 9728 metadata: the resource and its issuer | Added by the MCP SDK; tells a client where to get a token |

None of them returns claim, policy, document or seat data. A metric label is a route template or a known
tool name, never a raw path, claim or seat (`tests/test_metrics.py`).

The protected API routes are `POST /v1/claims/{id}/recommendation`, `POST /v1/claims/{id}/escalation`
(D-049) and `GET /v1/claims/{id}/clauses/{clause_id}` (D-048).

## Door tools

| Tool | Reaches | Called by |
|---|---|---|
| `get_claim(claim_id)` | CMS claim and assignment | Pipeline code: the gate's first call |
| `get_policy(claim_id)` | PAS, as of the loss date | Pipeline code |
| `get_claim_documents(claim_id)` | Document store | Pipeline code |
| `search_clauses(claim_id, query)` | Clause library, on the claim's form | Coverage Check and Claim Assessment, the only model tool. Code binds `claim_id` to the request's claim; one a model names anyway goes to the gate |
| `get_clause(claim_id, clause_id)` | Clause library, on the claim's form; a clause carrying instructions is withheld | API code, for the page's cited wording (D-048). Never offered to a model |
| `submit_draft_recommendation(claim_id, idempotency_key, draft)` | CMS, the draft write | Pipeline code |
| `escalate_claim(claim_id, escalation)` | CMS, the only other write: to SIU or a supervisor, no outcome | API code (D-049). Idempotent on run and target; never a model |
| `whoami()` | Seat registry | Pipeline code |

## Audit

Every call writes one row, before it returns, to `runtime/audit.jsonl`:
`ts, request_id, correlation_id, acting_identity, role, scope, action, resource, decision, reason`, plus
a hash chain. A sample is in [docs/evidence/m4](../evidence/m4/README.md).

A call refused for its token is audited too (D-043). Its row has:
- `acting_identity`: `unauthenticated`, or the seat when the token named a revoked or expired one;
- `action`: the tool or method;
- `resource`: the claim it named;
- `decision`: `deny`;
- `reason`: one of `missing_token`, `malformed_authorization`, `unknown_token`, `revoked_token` or
  `expired_token`.

No row holds a token or its hash.

**The daily cap (D-048).** With `DOOR_DAILY_CAP` set (100 on the pilot host), each seat gets that many
`get_claim` calls, one per recommendation, per UTC day. Past it the door refuses with `429 rate_limited`
and an audit row with `reason=daily_cap`, before the claim is read or any model runs.

Unauthenticated calls share one rate bucket at the door. With it empty they get `429`. Instead of a row
each, one summary row per minute (`action=rate_limited`, `resource=door`) carries `suppressed_count`,
the number of calls refused in that window. Every attempt is counted, and a flood can't grow the file.
