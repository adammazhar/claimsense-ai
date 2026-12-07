# ClaimSense AI: Change Log for the Charter and the SoW

The charter and the SoW were signed off at Milestones 1 and 2, and each stays within 2 pages. Every
change to scope, systems, schedule or terms since then is recorded here, with the decision behind it
in [DECISIONS.md](../../DECISIONS.md). The SoW's change-control clause (§9) applies to each one.

| Date | Changes | What changed | Decision |
|---|---|---|---|
| 2026-10-31 | Charter §5 | Outcomes mapped to the instructor's labels; 5 evaluation cases per outcome | D-015 |
| 2026-10-31 | Charter §7, risk R2 | The IK lab account denied S3 and Bedrock; evidence moved to a personal account until access arrived | D-012, R2 |
| 2026-11-07 | Charter §4 | The instructor's synthetic claims are a separate blind set, not tuning data | D-025 |
| 2026-11-07 | SoW §3 (acceptance) | A live-model gate in CI on code changes, on top of the mock gate | D-026, D-030 |
| 2026-11-11 | Charter §3 | Every system is reached through one governed MCP door under the adjuster's own token. Agents get one tool, `search_clauses` | D-031 to D-037 |
| 2026-11-11 | Charter §3 | Identity: seat bearer tokens, hashed and revocable, standing in for the client's OIDC with token exchange | D-033 |
| 2026-11-11 | Charter §7, risk R2 | The IK lab account was granted S3 and Bedrock. The models stay on OpenAI; Bedrock is a production option | D-039 |
| 2026-12-03 | SoW §10 (dependencies) | The models run on the engagement lead's own OpenAI account, under a spend log | D-044 |
| 2026-12-05 | Charter §4, SoW §3 | The 150-case suite has three adversarial families, and its gate is set at 95% with zero adversarial failures, above the 85% accuracy floor | D-045, D-046 |
| 2026-12-05 | Charter §3, SoW §4 | A second write, `escalate_claim`, which records an escalation and decides nothing | D-049 |
| 2026-12-05 | SoW §2 (deliverables), §10 | A pilot host on AWS EC2 with a page, HTTPS, metrics, a dashboard and one alarm, in place of the planned ECS footprint | D-047, D-048 |
| 2026-12-07 | SoW §2 | The alarm topic's own KMS key; the deploy guard; the corpus as a data file | D-050, D-051, D-052 |
| 2026-12-07 | Charter (form) | Trimmed back to 2 pages; the amendments above moved here | — |
