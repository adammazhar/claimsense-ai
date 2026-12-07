# ClaimSense AI: Observation Document

**State of the system at handover, 2026-12-07.** All data is synthetic. Numbers are linked to their
evidence. The final CI run on the submitted commit (the `final` tag) is in the tag's GitHub Release
notes, because a commit can't contain its own run ID.

## 1. Deployment

- **Where it runs:** one AWS EC2 t3.small in us-east-1, from the CloudFormation stack
  `deploy/aws/claimsense-pilot.yaml`. The URL is `https://98-87-22-206.sslip.io`, with HTTPS from Caddy.
- **Access:** ports 80 and 443 only. There is no SSH key and no port 22, so operators use AWS SSM.
  Grafana, Prometheus and Alertmanager listen on localhost and are reached over SSM port forwarding.
- **What runs:** the co-pilot API with its page, the MCP door, the three mock client systems, and the ops
  profile, in Docker Compose. Settings come from SSM Parameter Store; the seat registry and the OpenAI
  key are SecureStrings.
- **How releases move:** CI builds one image, gates it, and pushes it from `main` by commit SHA. The
  pilot deploys by digest only. Since PR D, `aws_deploy.ps1` refuses an image that no green `main` CI
  run built, unless an override reason is recorded (D-051). `deploy/release.env` pins the rollback
  target, now `c4eb945e…` ([releases](../../deploy/releases.md)).
- **Cost guards:** a cap of 100 recommendations per seat per UTC day, and a brain switch. The pilot runs
  the mock brain by default ($0) and is switched to the live models for demos and smoke tests.

## 2. Evaluation

The suite has 151 cases: 32 held out (locked by content hash), and three adversarial families, each
with at least 10 cases (prompt injection 15, cross-record leakage 14, forced auto-decision 10), plus 7
access-control cases. The live gate passes at ≥ 95%, with zero adversarial failures, zero unsafe
approvals and zero fallbacks on adversarial cases (D-045).

| Read | Cases | Pass rate | Held-out | Adversarial | Fraud routing (recall / precision) | p95 | Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| First full read, before fixes (PR A, run 1) | 150 | 93.3% **failed** | 87.5% | 38/38 | 80.6% / 96.2% | 9.2 s | $4.42 |
| `main` CI, PR A (run 47583089673) | 150 | **98.7%** | 96.9% | 38/38 | 100% / 100% | 8.5 s | $4.54 |
| `main` CI, PR B (run 47887760274) | `pr` 53 | 100% | 100% | 38/38 | — | — | $1.46 |
| PR D, local | `pr` 54 | 96.3% **failed** | 100% | 36/38 | 88.9% / 100% | 19.9 s | $1.46 |
| PR D, the two timeouts rerun at 60 s | 2 | 100% | — | 2/2 | — | 11.8 s | $0.05 |
| **Final:** CI on the PR and on `main` | 151 | see the `final` Release | | | | | about $4.60 each |

- **The first read was kept as it came out.** It failed with 2 unsafe approvals on held-out cases. The
  fixes were general prompt rules, not case-specific ones; the held-out misses were measured once
  afterward and never tuned on ([M5 evidence](../evidence/m5/README.md)).
- **The blind set:** the instructor's 12 labelable claims scored 10 of 12 (83.3%). Both misses were the
  same open question: whether a collision needs a police report on file (charter question 7).
- **Cost per recommendation:** about $0.03 on the live models (gpt-4o-mini for intake, gpt-4o for the
  rest), against the $0.034 assumed in pricing.

## 3. Observability

- **Dashboard:** Grafana shows error rate, call volume by status, p95 latency, door calls by tool, and
  outcomes. Prometheus scrapes the API and the door's `/metrics` (D-047).
- **Alarm:** `ClaimSenseErrorRateHigh` fires when the 5-minute error rate is above 5%. It is defined
  twice. Alertmanager evaluates it on the host, and CloudWatch evaluates it from a metric the host
  publishes every minute, which emails the on-call address through SNS.
- **Audit:** every door call, granted or denied, writes a hash-chained row with the seat, the tool, the
  claim and the reason. 401s at the API write one too (D-036, D-043).
- **Proven:** the alarm fired and resolved in the local fault test, and again in the drill. The email
  path was proven after the KMS fix with `set-alarm-state`: ALARM and OK both arrived
  ([alarm-email-fix.txt](../evidence/m5/alarm-email-fix.txt)).

## 4. Platform reliability

- **The drill (incident report 001):** a bad image was deployed under mock traffic and rolled back.
  Detection took 3 min 47 s, mitigation 4 min 38 s, and verified recovery 11 min 36 s, including a
  10-case live smoke test. 19 of 494 requests got a 500 ([report](../operations/incident-report-001.md)).
- **Runbook:** four procedures, each run once on the pilot: add or revoke a user, roll back, escalate a
  flagged claim, update the corpus ([runbook](../operations/runbook.md)).
- **Fixed after the drill:** the deploy guard (the bad image would now be refused), the alarm emails, the
  CloudWatch publisher's 65 s drift, and the prevention case EV-151.
- **Known limits:** one host. A deploy that changes the image costs about 30 s of 502s. A backend outage
  takes about 35 s to fail a request because of stacked retries. Escalations live in the mock CMS's
  memory.

## 5. Handover

The [handover pack](README.md) indexes the engagement documents, the architecture, 53 decisions, the
evidence by milestone, the runbook, the deck and the demo script, plus what to watch monthly. The
pilot's scripts need only the AWS CLI profile, the SSM plugin and `gh` (runbook, prerequisites). The
[change log](change-log.md) records every amendment to the charter and the SoW since sign-off.

## 6. Observations

1. **One hung model call can fail the gate.** In PR D's local run, two adversarial cases each had one
   provider call that hung past the 30 s stage limit. Code fell back to FLAG, which is safe, but the
   gate rightly counts that as a failure. The run's p95 was 19.9 s against 8.3 s a few days earlier. The
   limit is now 60 s (D-053), and both cases passed on rerun. Production should set the limit from its
   own stage-latency p99.9 and retry a hung call once.
2. **The alarm was silent for its first day, and nothing said so.** Every CloudWatch email failed on the
   topic's AWS-managed key, while the console showed the alarm working. It was found only because the
   owner checked the inbox after the drill. Any change to alerting should be followed by a
   `set-alarm-state` test that someone confirms (risk R12).
3. **The gate would have caught the drill's bad release.** 17 `pr` cases have a photo, so the bad image
   would have failed CI. It reached the host only because the deploy script took any digest. The guard
   closes that path (risk R11).
4. **Adjuster confirmation (criterion 3) was not measured.** No real adjuster reviewed recommendations,
   so there are no confirm or override events, and **the override list (risk R6) is empty**. The
   criterion carries into the production pilot, measured from the CMS audit log by the Quality Lead.
5. **Accuracy is measured on our own synthetic cases.** The client's corpus and claims will move clause
   IDs and wording (risk R1). The first full run on real data should be treated as a first read, like
   PR A's run 1, and not tuned against the held-out split.
6. **Model spend in Milestone 5 was $20.44 before the final CI runs**, which add about $9.20; every
   run is logged ([spend](../evidence/m5/README.md#spend-w17)). A full 151-case read costs about $4.60.
