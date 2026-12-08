# ClaimSense AI: Handover Pack

For the team that takes ClaimSense over: Claims IT (the pilot and its releases), the Claims Quality Lead
(the evaluation suite), and Compliance (the policy corpus). Everything is in this repository; nothing
here depends on access to the engagement lead.

**Begin with:** the [observation document](observation.md) for the state of the system at handover,
then the [runbook](../operations/runbook.md) before touching the pilot.

## The engagement

| Document | What it holds |
|---|---|
| [Charter](../engagement/charter.md) and [SoW](../engagement/sow.md) | The scope and terms as signed off |
| [Change log](change-log.md) | Every amendment to the charter and the SoW since sign-off |
| [Success criteria](../engagement/success-criteria.md) | The four criteria and the five guardrails |
| [Stakeholders and RACI](../engagement/stakeholders.md) | Who owns what, and who signs off |
| [Pricing](../engagement/pricing.md) | The commercial model, reproduced by `scripts/pricing.py` |
| [Risk register](../engagement/risk-register.md) | Open risks with early-warning signals, including the two that fired in Milestone 5 |
| [Access control](../engagement/access-control.md) | Who can see which claims, and the scope matrix |

## The system

| Document | What it holds |
|---|---|
| [Architecture](../architecture/architecture.md) | The components, the code/model boundary, and the alternatives considered |
| [The MCP door](../architecture/mcp-door.md) | The one governed path to the client systems: scope, audit, tools |
| [Contracts](../architecture/contracts.md) | The typed contracts for the three client systems |
| [DECISIONS.md](../../DECISIONS.md) | 55 decisions, each with its reason, alternatives and when to revisit it |
| [Releases](../../deploy/releases.md) | Every good release by digest, with its CI run |

## Operations

| Document | What it holds |
|---|---|
| [Runbook](../operations/runbook.md) | Prerequisites, four procedures (trigger, dashboard, decision, command, verification) and known issues |
| [Incident report 001](../operations/incident-report-001.md) | The drill: a bad release, detected, rolled back, verified |
| Dashboard | Grafana on the pilot, reached over SSM port forwarding (runbook, prerequisites): error rate, call volume and p95 latency, with the alarm |

## Evidence

| Milestone | Evidence |
|---|---|
| M3: the agents under change control | [docs/evidence/m3](../evidence/m3/README.md) |
| M4: integration and access control | [docs/evidence/m4](../evidence/m4/README.md) |
| M5: the suite, the gate, the pilot, the drill, the runbook | [docs/evidence/m5](../evidence/m5/README.md) |

## The final presentation

| Document | What it holds |
|---|---|
| [Presentation](presentation.md) ([PDF](presentation.pdf)) | The steering-committee deck |
| [Demo script](demo-script.md) | The timed live demo, under 10 minutes, on the pilot |
| [Narration](narration.md) | The spoken track for the demo, one audio file per segment |
| [Observation document](observation.md) ([PDF](observation.pdf)) | Deployment, evaluation, observability, reliability, handover, observations |

## What to watch every month

| Watch | Where | Act when |
|---|---|---|
| Error rate and the alarm history | Grafana; CloudWatch alarm `ClaimSenseErrorRateHigh` | Any alarm, or any "Failed to execute action" (risk R12) |
| p95 latency | Grafana | Above 45 s (the criterion is 90 s) |
| Live gate results | The `main` CI runs | Any failed gate, any unsafe approval, any adversarial failure |
| Held-out accuracy | The full run's report | Below 90%, or more than 10 points under tuning accuracy (risk R3) |
| Model spend | OpenAI usage; each run prints its cost | Above $0.05 a claim, against the $0.034 assumed in pricing |
| Seat roster | `issue_seat_tokens.py` output; the door's audit | A seat that left still has a token; tokens expire after 60 days on the pilot |
| Overrides | The CMS audit log | An override rate above 20%, or a reason code that repeats (risk R6) |
| Unvetted deploys | SSM parameter `/claimsense/unvetted-deploy` and its history | Any entry |
