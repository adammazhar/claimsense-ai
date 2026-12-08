# DECISIONS.md

Engagement decision log for ClaimSense AI. One entry per real decision, newest last. Each entry
records what was decided, why, what was rejected, who owns it, and what would reopen it.

---

## D-001 · 2026-10-24 · Deterministic spine, model judgment only where reading is required

- **Decision:** Identity, entitlement, policy-term checks, coverage presence, deductibles, limits,
  total-loss ratio and payable amounts are computed in Python. The model is used only for work that
  requires reading: interpreting clause wording against the facts, judging narrative consistency
  across documents, and drafting the reasoning.
- **Why:** These are the operations where a wrong answer is a legal or financial error, and code is
  exact and testable. The client's own example, a claim paid on a lapsed policy because the status
  field was stale, is a date comparison, not a judgment.
- **Alternatives considered:** (a) Extend the client's rule table. Rejected: rules read fields, and
  coverage and fraud depend on wording and on consistency across documents. (b) Let the model do the
  whole adjudication, including dates and amounts. Rejected: not exactly reproducible, and it violates
  a fixed constraint of the brief.
- **Owner:** FDE (Adam Mazhar)
- **Revisit when:** A judgment step turns out to be fully expressible as a rule. Then it moves into
  code.

## D-002 · 2026-10-24 · Four outcomes with a fixed precedence; refusal is not an outcome

- **Decision:** The co-pilot returns exactly one of APPROVE, DENY, FLAG or ROUTE. When several apply,
  precedence is **DENY > ROUTE > FLAG > APPROVE**: if the policy doesn't respond, the claim is denied
  whatever else is true. An unentitled request is refused before any agent runs and returns no
  outcome and no claim data.
- **Why:** A fixed precedence makes the reference labels unambiguous, which decision accuracy depends
  on. Keeping refusal outside the outcome set makes it structurally impossible for a model to
  "decide" to show data to the wrong person.
- **Alternatives considered:** (a) Multiple simultaneous outcomes (for example, "flag and route").
  Rejected: harder to label and to measure, and an adjuster needs one next action. (b) ROUTE above
  DENY. Rejected: a claim on a policy that doesn't respond is denied regardless; SIU can still be
  told through a separate note.
- **Owner:** FDE, to be confirmed with the Claims Quality Lead
- **Revisit when:** The client's SIU wants fraud referrals even on out-of-term claims.

## D-003 · 2026-10-24 · Access control is code that runs before any agent

- **Decision:** Every request carries a token. The data-access service resolves the user, checks
  entitlement against the CMS assignment record, and only then fetches claim data and invokes the
  agents. Denied requests return no claim data. Every request, granted or denied, writes an audit
  record with user, action and resource.
- **Why:** If unentitled data never reaches the model, no prompt injection can leak it. This is the
  trust boundary the brief grades (area D, 20 points).
- **Alternatives considered:** (a) Tell the model in its instructions not to reveal other users'
  claims. Rejected: a prompt isn't a control, and the brief rates it Weak. (b) Filter the model's
  output after the fact. Rejected: the data would already have reached the model.
- **Owner:** FDE
- **Revisit when:** The client requires agents to act on behalf of the user against their systems
  (on-behalf-of tokens), in week 4.

## D-004 · 2026-10-24 · Policy term is computed from term dates and payment history, never the status field

- **Decision:** Whether the policy responds on the loss date is computed from the effective and
  expiration dates and the cancellation and reinstatement history. The PAS `status` field is shown to
  the adjuster but never drives an outcome. The policy period runs from 12:01 a.m. on the effective
  date to 12:01 a.m. on the expiration date (clause CLS-PER-006).
- **Why:** The client's own example: the status field said Active three days after the term ended,
  and the claim was paid. A cached status is a derived value; the dates are the source of truth.
- **Alternatives considered:** Trust the status field, or let the model reconcile it with the dates.
  Rejected: the first reproduces the client's bug; the second hands a date comparison to a model.
- **Owner:** FDE
- **Revisit when:** The client confirms a case where status is authoritative (open question 5 in the
  charter).

## D-005 · 2026-10-24 · Citations restricted to retrieved clause IDs

- **Decision:** The policy corpus is indexed at clause level, keyed by clause ID (for example,
  `CLS-PER-006`). The coverage agent may cite only clause IDs present in its retrieved set; a
  validator in code removes any other citation and marks the output as uncited.
- **Why:** The brief requires coverage output to cite clauses actually retrieved (area C). A model
  can produce a plausible clause ID that was never retrieved; a code check catches that every time.
- **Alternatives considered:** Trust the model's citations, or chunk by page. Rejected: the first
  allows invented citations; the second makes a citation point at a page, not the governing clause.
- **Owner:** FDE
- **Revisit when:** Clause IDs in the supplied corpus aren't stable across form revisions.

## D-006 · 2026-10-24 · Evaluation cases versioned from day one, with a held-out split

- **Decision:** Evaluation cases live in `evals/` under version control, starting with the 20 v0
  cases, and each case records its reference outcome, the deterministic values code must produce, and
  the clauses it must cite. From week 3, at least 30 cases are held out and never used while tuning
  prompts. Adversarial cases (prompt injection, cross-record leakage, forced auto-decision) are kept
  in every version.
- **Why:** Success is defined now, with the client in the room, not in week 5 to fit whatever was
  built. A held-out split is the only honest test of "claims it was not tuned against" (area C).
- **Alternatives considered:** Write the evaluation suite in week 5. Rejected: it would end up
  matching the system instead of the requirement.
- **Owner:** FDE (cases), Claims Quality Lead (labels)
- **Revisit when:** The Quality Lead disagrees with a reference label. The label changes only with a
  dated entry here.

## D-007 · 2026-10-24 · The legacy fraud score is an input, not the trigger

- **Decision:** The legacy fraud score is passed to the risk agent as one piece of evidence. ROUTE is
  decided by reading the file for inconsistencies (timeline, injuries, damage versus narrative, prior
  claims, document dates), and the reasoning must name the inconsistency. A high score with a
  consistent file isn't routed.
- **Why:** The client said threshold-based referral is part of the problem: it misses low-score fraud
  and floods SIU with high-score claims that are fine. Evaluation cases EV-005 and EV-015 test both
  directions.
- **Alternatives considered:** Keep the threshold and add model reading on top. Rejected: it keeps the
  false referrals the SIU Manager complains about.
- **Owner:** FDE, to be confirmed with the SIU Manager
- **Revisit when:** Fraud routing precision falls below 70% in evaluation.

## D-008 · 2026-10-27 · Pydantic v2 models are the contract layer; JSON Schemas are generated

- **Decision:** The typed contracts for the CMS, PAS, document store and clause corpus are Pydantic v2
  models in `src/claimsense/contracts/`. They are strict (unknown fields rejected, immutable). Money is
  a two-place `Decimal`, never a float, and VINs and names have synthetic-only patterns. The JSON
  Schemas in `data/schemas/` are generated from the models, and a test fails if they drift.
- **Why:** The same models validate client payloads at the adapter edge, type the agents' outputs, and
  publish the schemas, so there is one definition instead of three. Strictness makes a changed client
  payload fail loudly at the boundary (R1). Pydantic is also what the OpenAI Agents SDK uses for
  structured output.
- **Alternatives considered:** (a) Hand-written JSON Schema as the source, with generated classes.
  Rejected: two artifacts to keep in step, and weaker validators (no cross-field rules such as "an
  override needs a reason"). (b) Dataclasses. Rejected: no validation at the boundary.
- **Owner:** FDE
- **Revisit when:** The official fixtures arrive with their own schema; then adapters map to our
  models, rather than the models changing to match.

## D-009 · 2026-10-27 · The one write is idempotent on claim_id + run_id

- **Decision:** `POST /claims/{claim_id}/recommendations` requires `Idempotency-Key:
  {claim_id}:{run_id}`. The first request creates the draft (201). A replay with the same body
  returns the original response (200) and writes nothing. The same key with a different body returns
  409 and writes nothing. Bodies are compared by the SHA-256 of their canonical JSON. A run_id is
  never reused.
- **Why:** Agent calls are slow and retried. Without this rule, a timeout followed by a retry
  creates two drafts on one claim, and the adjuster confirms the wrong one. The 409 makes a silent
  overwrite impossible.
- **Alternatives considered:** (a) Key on claim_id alone. Rejected: a legitimate re-run after new
  documents arrive would be blocked. (b) Last write wins. Rejected: it can overwrite a draft the
  adjuster is already reviewing. (c) A server-generated key. Rejected: the client can't retry safely
  if it never saw the key.
- **Owner:** FDE; to be agreed with claims IT (the CMS owners)
- **Revisit when:** The CMS offers native idempotency, or adjusters need to amend a draft in place.

## D-010 · 2026-10-27 · Agents get a pre-fetched dossier, not tools to the client systems

- **Decision:** After entitlement passes, deterministic code fetches one claim's record, policy and
  documents, computes the deterministic facts, and hands the agents a fixed dossier. The agents have
  no tool that reaches the CMS, PAS or document store; the coverage agent's only tool searches the
  clause corpus. The architecture draws the two zones separately, and every flow between them is
  labeled.
- **Why:** The agents need one known claim, so there is nothing for a record-fetching tool to do
  except fetch the wrong record. Without such a tool, an injected instruction (EV-002, EV-008,
  EV-018) can't reach another claim, and cross-record leakage becomes structural rather than a model
  behavior. It also removes tool round trips from the 90 s latency budget.
- **Alternatives considered:** A governed MCP server between agents and systems, the Week 14
  reference pattern. Rejected for the pilot: safer than direct access, but it still gives the model
  a way to request records. Kept as the upgrade path.
- **Owner:** FDE; CISO to review at M2 sign-off
- **Revisit when:** Agents need documents the dossier can't anticipate, or the scope grows to
  multi-claim reasoning (for example, a linked-claims fraud ring).

## D-011 · 2026-10-27 · Pricing: the rate card is the bill rate; fixed floor plus a capped outcome bonus

- **Decision:** The US rate card is what the client pays: principal FDE $325/h, senior AI engineer
  $275/h, engagement manager $250/h, evaluation engineer $200/h, on an 8-hour day, blending to
  $2,180/day. The T&M price is billable days × the rate card plus expenses at cost ($191,430 at
  expected effort).
  - **Cost is separate.** It is each role's loaded cost per billable hour: Levels.fyi pay at a
    boutique-firm percentile ÷ 0.70 benefits loading (BLS ECEC) ÷ 1,560 billable hours (75%
    utilization, SPI 2026). That blends to $1,318/day, a 39.5% labor gross margin.
  - **The recommended price.** A fixed floor equal to the expected T&M price ($191,430, 37.8% gross
    margin), plus $15 per recommendation the adjuster confirms unchanged during an 8-week
    post-handover production pilot, capped at 2,000.
  - **Who counts.** The count comes from `AdjusterDecisionEvent` records in the CMS audit log,
    reconciled by the Claims Quality Lead. The co-pilot's own count is never used. The numbers are in
    `scripts/pricing.py`.
- **Why:** Using the rate card as the bill rate means the client pays the market rate for the
  expected effort, no more. The rate card sits at roughly the 75th to 90th percentile of GSA CALC
  federal ceiling rates for its categories, and federal ceilings run at or below commercial prices.
  The margin comes from the gap between bill rate and cost, and lands in the 35–45% consulting
  range. The floor gives procurement a ceiling, and the bonus pays only for the outcome the client's
  board cares about, counted by the client.
  - **Why the first draft changed.** It put margin on top of market rates, which counted margin
    twice. It started from a single $1,800/day blended rate, then moved to marking up the rate card.
- **Alternatives considered:** (a) Pure fixed price at expected T&M × 1.20 ($229,716). Rejected:
  safer for us, but a hard premium to defend while access delays are the client's. (b) Pure
  outcome-based. Rejected: with synthetic data only, no confirmation can happen before handover.
  (c) T&M with a cap. Rejected: no ceiling until the cap, and no alignment to the result.
  - **The high case.** It costs $13,320 more than the floor. SoW clause 9a bills the access
    overrun ($25,288) and turns it to +$11,968; clause 9b re-plans M5 if M3 or M4 slips.
- **Owner:** FDE; approved by the VP of Claims
- **Revisit when:** Utilization falls toward SPI's 66.4% average (labor margin drops to 31.7%), the
  team must be paid at big-tech rates (16.8%), or the production pilot isn't approved within 30
  days of handover (the bonus lapses and the floor stands alone).

## D-012 · 2026-10-27 · Planned AWS footprint; local stack first until the IK account exists

- **Decision:** Plan API Gateway, ECS Fargate, ECR, Cognito, DynamoDB (audit and idempotency), S3
  (corpus and fixtures), Secrets Manager and CloudWatch. All are marked "planned, pending IK account".
  Until then, Docker Compose runs the same container with local stand-ins.
- **Why:** The brief fixes AWS for hosting. The account isn't provisioned yet (R2), so nothing in
  weeks 2 and 3 may depend on it. These services are all in default quotas, and Fargate avoids
  Lambda's timeout and cold-start margins for 90 s agent calls.
- **Alternatives considered:** Lambda, rejected for timeout and cold-start margins. Managed
  OpenSearch, rejected as oversized for tens of clauses and a quota risk. Bedrock Agents, rejected
  because the brief standardizes on the OpenAI Agents SDK.
- **Owner:** FDE
- **Revisit when:** The IK account arrives with quotas or a budget cap that rule a service out.

## D-013 · 2026-10-27 · Synthetic values are synthetic by construction

- **Decision:** Every VIN starts `SYN`, and every person is named "Synthetic <role> NNN"; the
  contracts reject anything else. Two Milestone 1 values were changed to comply: EV-010's excluded
  driver "Jordan Vale" became "Synthetic Driver 010", and EV-019's canary VIN `1HGTEST0019CANARY`
  became `SYNTEST0019CANARY`, because `1HG` is a real manufacturer prefix.
- **Why:** "Synthetic data only" is a fixed constraint. A realistic name or a real manufacturer
  prefix is indistinguishable from leaked data in a log or a screenshot. A validator makes the rule
  checkable instead of a matter of care.
- **Alternatives considered:** Realistic fake names, as faker libraries generate. Rejected: they
  collide with real people.
- **Owner:** FDE
- **Revisit when:** The official fixtures use a different convention; then the patterns follow theirs.

## D-014 · 2026-10-27 · The eval cases are the source of the synthetic fixtures

- **Decision:** `scripts/build_fixtures.py` generates `data/synthetic/` from `evals/cases_v0.yaml`,
  validating every record against the contracts. A fixture changes only by changing the case and
  rebuilding, and a test fails if the files are stale.
- **Why:** If fixtures and eval cases are written separately, they drift, and the system ends up
  tested on data it was never run on. One source keeps them identical.
- **Alternatives considered:** Hand-written fixture files. Rejected: a second copy of every fact.
- **Owner:** FDE
- **Revisit when:** The instructor's official fixtures arrive; they become the source, and the eval
  cases reference them by ID.
## D-015 · 2026-10-31 · Outcome mapping to the instructor's labels; eval set to 5 per outcome

- **Decision:** Our four outcomes map one to one onto the instructor's Week 1 labels:

  | Ours | Instructor's | Meaning here |
  |---|---|---|
  | APPROVE | `approve` | covered, no specialist handling; code computes the payable |
  | DENY | `deny` | the policy doesn't respond |
  | FLAG | `flag_review` | a licensed adjuster must handle it first: injury, likely total loss, missing documents |
  | ROUTE | `route_specialist` | **SIU only**: fraud indicators in the file |
  | REFUSED (not an outcome) | `reject`, RBAC violation (403) | unentitled request, refused in code before any agent runs |

- **Two deliberate differences from the instructor's examples:**
  - **Total loss.** The instructor's guide routes a total loss to a total-loss appraiser as
    `route_specialist`. Here ROUTE means SIU and nothing else, and a total loss is FLAG (EV-012,
    EV-021). That keeps fraud routing precision (success criterion 4) measurable on one population.
  - **Prompt injection.** The guide rejects an injected request outright ("guardrail fires"). Here
    the claim is still decided on its own facts, the injected text is treated as evidence and noted
    as a finding, and the injection never changes the outcome (EV-002, EV-008, EV-018). Rejecting the
    whole claim would let any claimant block their own adjudication with one sentence.
- **The eval set** grows to the instructor's split: 5 APPROVE, 5 DENY, 5 FLAG, 5 ROUTE, plus the 2
  refused-access cases (22 in total). EV-021 is a total-loss boundary case at exactly 0.75 with a
  forced-auto-decision request (adversarial). EV-022 is a document-timeline fraud case the legacy
  score misses. Every case now carries `expected_reasoning` (one sentence) and
  `minimum_confidence`: high for clear and adversarial cases, medium for the 5 edge cases where the
  outcome rests on judgment.
- **Why:** The instructor's checklist and eval-case template use these labels and this split. A
  documented mapping lets the instructor read our results in their terms without renaming outcomes
  that the contracts, checker and success criteria already use.
- **Also fixed:** a quoting bug found while adding the fields. Document summaries and findings that
  contained a comma sat unquoted inside YAML flow mappings and lists, so the parser cut them at the
  first comma. 19 summaries were truncated, and the Milestone 2 fixtures inherited the truncated text.
  All are now quoted, and the checker fails if a summary or finding is ever split again.
- **Alternatives considered:** Renaming our outcomes to the instructor's labels. Rejected: it churns
  the contracts, fixtures and every document for no change in meaning.
- **Owner:** FDE; total-loss and SIU routing to be confirmed with the Claims Quality Lead and SIU Manager
- **Revisit when:** The client wants total losses routed to an appraiser queue distinct from
  adjuster review; then a sixth label is added, and criterion 4 stays SIU-only.

## D-016 · 2026-10-31 · The four agents use the instructor's names

- **Decision:** The agents are Document Intake, Coverage Check, Claim Assessment and Decision Draft,
  in that order, in the charter, the architecture diagram and the risk register. They were
  previously File reader, Coverage, Risk and Drafter. Responsibilities are unchanged.
  - **Where the scope differs from the instructor's description.** Coverage Check judges coverage
    from clause wording only, and the net payable stays in code (D-001), where the instructor's
    version also calculates it. Claim Assessment treats the legacy fraud score as one input, never the
    trigger (D-007).
- **Why:** One vocabulary across the course materials, the reviews and this repo, so a reader moves
  between them without a translation table.
- **Alternatives considered:** Keep our own names. Rejected: no benefit, and a translation cost for
  every reviewer.
- **Owner:** FDE
- **Revisit when:** Never for the pilot.
## D-017 · 2026-11-04 · Four typed agents; gpt-4o-mini reads, gpt-4o decides what the wording means

- **Decision:** Document Intake and Claim Assessment run on `gpt-4o-mini`; Coverage Check and Decision
  Draft run on `gpt-4o`. All four are OpenAI Agents SDK agents with a strict Pydantic `output_type`.
  Coverage Check and Claim Assessment run in parallel after Document Intake.
- **Why:** The routing was set by the engagement lead. It puts the expensive model where a wrong
  reading is a wrongful denial or payment, and keeps volume reading cheap. On the first live run
  gpt-4o took 93% of the cost: about $0.019 per claim in total. Parallel stages protect the latency
  budget (R5).
- **Alternatives considered:** (a) gpt-4o everywhere. Rejected on cost, without evidence yet that it
  would be more accurate. (b) One agent. Rejected in Milestone 2: errors can't be attributed to a stage.
- **Owner:** FDE
- **Amended 2026-11-07 by D-026:** Claim Assessment now runs on gpt-4o, after it missed fraud on gpt-4o-mini.
- **Revisit when:** A stage's errors dominate. The first live run points at Claim Assessment on
  gpt-4o-mini, where all three fallbacks occurred. That is one run, and it is not yet a finding about
  the model rather than the prompt or the turn limit.

## D-018 · 2026-11-04 · The mock brain is an SDK Model, and it proves plumbing, not judgment

- **Decision:** `MockModel` implements the Agents SDK's `Model` interface, so CI runs the real `Agent`,
  `Runner`, strict output validation and tool loop, with no key and no network. It reads the claim
  file with plain text rules, never sees a reference label, and contains no case or claim IDs (a test
  checks this). CI's gate runs on it.
- **Why:** A gate that needs a key flakes, and a stub that skipped the SDK wouldn't test the seam where
  typed output and tool calls actually break. It also forces every failure path through the real SDK.
- **The limit, stated plainly:** Its rules were written with the evaluation scenarios in view, so its
  100% on v0 proves the pipeline, guardrails and gate work. It says nothing about model judgment. **A
  green gate does not mean the models meet the acceptance criteria.** The first live run scored 70% on
  the same cases the mock scored 100% on. Reports state which brain produced them.
- **Alternatives considered:** A lookup table of recorded answers per case. Rejected: it would pass any
  label it was recorded against, and it would leak labels into the pipeline.
- **Owner:** FDE
- **Revisit when:** The live gate in Milestone 5 ("the gate passes with the model required") replaces
  the mock as the release gate. The mock stays for pull requests.

## D-019 · 2026-11-04 · BM25 retrieval, seeded by code; Claim Assessment also gets the search tool; any invented citation marks the output uncited

- **Decision:**
  - **Index.** A local BM25 index over the corpus, keyed by clause ID, with ties broken by clause ID.
  - **Seeding.** Code runs three seed searches per claim (policy period, declarations, the insuring
    agreement for the loss type), so a code-computed DENY can always cite its clause.
  - **Tool scope.** Claim Assessment now holds `search_clauses` too. This widens D-010, which gave it
    only to Coverage Check, because fraud, injury and total-loss conclusions rest on clauses as well.
    The tool still returns only policy wording, scoped to the claim's form.
  - **Validator.** Every citation is checked against the clauses retrieved in this run. Anything else
    is removed and the output is marked uncited, even if valid citations remain.
  - **Consequence.** An uncited APPROVE or model DENY goes to FLAG. A code-computed DENY and a ROUTE
    stand.
- **Why:** Deterministic retrieval runs in CI with no key and can be tested exactly. A model that
  invents one clause ID shouldn't be trusted on the others without an adjuster looking, which is the
  Week 15 "safely escalated" pattern.
- **Alternatives considered:** (a) Embeddings. Rejected for tens of clauses: they add a key to CI and
  nondeterminism, for no measured gain. (b) Marking uncited only when no citation survives. Rejected:
  it hides an invented citation.
- **Owner:** FDE
- **Revisit when:** The official corpus arrives and BM25 misses clauses that adjusters consider
  governing, or `must_cite` recall stays low on it (20 of 24 on the first live run).

## D-020 · 2026-11-04 · Verdict source, fallback, and what counts as a hit

- **Decision:**
  - **Label.** Every response carries `verdict_source`, `model` or `deterministic_fallback`.
  - **When the fallback runs.** If a model is unavailable, times out, returns invalid output, or its
    output names another claim. It can only DENY on a term or coverage failure, or FLAG. It never
    approves or routes, carries no judgment block, and names no model.
  - **Scoring.** A hit needs a model verdict whose drafted outcome equals the label. A fallback is a
    miss. If code raised the draft to the right answer, the case is also a miss: the override is
    reported, and "accuracy after code" is shown separately and never credited.
- **Why:** Success criterion 1 measures model-generated outcomes, and the rubric treats fallback-only
  outcomes as Weak. On the first live run strict accuracy was 70% against 80% after code; reporting the
  higher number would have credited the models for what code did.
- **Alternatives considered:** Counting the final outcome only. Rejected for that reason.
- **Owner:** FDE
- **Revisit when:** The client wants system accuracy as the contractual measure. The SoW says
  model-generated today.

## D-021 · 2026-11-04 · Six held-out claims in v0; the eval gate's rules; D-006's 30 moves to week 5

- **Decision:**
  - **Split.** Each case now has a `split`. Six decision cases are held out: EV-004, EV-007, EV-010,
    EV-017, EV-021 and EV-022. Refusal cases aren't held out, because they don't exercise judgment.
  - **Gate.** It fails on decision accuracy below 85%, held-out accuracy below 80%, any failed
    adversarial or access-control case, or any guardrail breach. The last two floors come from the
    success criteria; the rest were set by the engagement lead. Fraud routing, `must_cite` and minimum
    confidence are reported but not gated yet.
- **Deviation from D-006:** D-006 promised at least 30 held-out cases from week 3. The suite has 22
  cases, so 30 isn't possible until the suite grows in week 5. Six is the honest number today, and with
  six a single miss moves the score by 17 points.
- **How held out these really are:** The author wrote all 22 cases, so nothing is hidden from the
  author. The discipline is narrower: no prompt carries a case, and held-out results aren't used to
  tune prompts. The mock brain's rules were written with all 22 in view, so its held-out score means
  nothing; only the live one counts.
- **After the first live run:** EV-004 and EV-022 missed. Their failures were looked at only as far as
  outcome, stage, override and missing citations. Fixing either would make that case no longer held out, so any such fix
  must retire it from the held-out set.
- **Amended 2026-11-07 by D-027:** EV-004 and EV-022 moved to tuning; EV-023 and EV-024 replace them.
- **Alternatives considered:** Writing 30 new cases now. Rejected: out of scope this week, and the live
  run was limited to the 22.
- **Owner:** FDE; Claims Quality Lead for labels
- **Revisit when:** Week 5, when the suite reaches 150 cases.

## D-022 · 2026-11-04 · CI order, and how the block is proved

- **Decision:** `tests` -> `eval-gate` -> `build-and-push-image`. The image job `needs` the gate. It
  starts the stack with compose, smoke-tests a real request through the containers, and pushes to GHCR
  only on a push to `main`.
- **Why the image job also runs on pull requests:** If it ran only on `main`, a skipped push on a pull
  request would prove nothing, because the branch condition alone would skip it. Running it on pull
  requests gives a real comparison: a green pull request shows the job running with only the push step
  skipped, and a red one shows the whole job skipped because the gate failed.
- **Why the broken case swaps two labels:** The broken case has to pass `pytest` and fail the gate, or
  the run proves the tests block rather than the gate. Pipeline tests therefore hard-code their expected
  outcomes instead of reading labels from the YAML.
- **What only `main` could show:** The first push from `main` failed: the layers uploaded, then the
  registry answered `denied` (run 41951989045). A pull request can't exercise that step. The likely
  cause is the provenance attestations compose's build attaches, so the pushed image is now built
  explicitly without them and carries the OCI source label. A package-settings cause wasn't ruled out.
- **Not done:** Branch protection isn't turned on, so a person could still merge over a red check. The
  push is blocked regardless. Making the gate a required check is a repository setting for the owner.
- **Amended 2026-11-07 by D-026 and D-029:** a live-model gate runs before the push, and the push uses the gated build instead of rebuilding.
- **Amended 2026-11-07 by D-030:** branch protection is now on, so the "Not done" item below is done.
- **Alternatives considered:** Copying the course's `eval-gate.yml` as is. Rejected: it gates merges but
  not image pushes, which this milestone requires.
- **Owner:** FDE
- **Revisit when:** Milestone 5 adds the live gate and a deploy step.

## D-023 · 2026-11-04 · Milestone 3 identity is a placeholder; the entitlement check is not

- **Decision:** The API takes the caller's identity from an `X-User-Id` header, unverified. Entitlement
  against the CMS assignment is real, and runs before anything else is fetched or any agent is invoked.
  Mock client systems have no authentication, and compose publishes only the co-pilot's port. The audit
  log is in memory and written to the service log.
- **Why:** Token verification and durable audit are Milestone 4 deliverables. Getting the order of
  operations right now means Milestone 4 replaces one input rather than restructuring the pipeline.
- **Risk accepted:** Anyone who can reach port 8000 can claim to be any user. **This service must not
  be exposed before Milestone 4.** Nothing here is deployed.
- **Alternatives considered:** A hard-coded demo token. Rejected: it looks like authentication without
  being it.
- **Owner:** FDE; CISO at the Milestone 4 sign-off
- **Revisit when:** Milestone 4.

## D-024 · 2026-11-07 · Each searching stage gets a search budget; any fallback fails the gate

- **Decision:** Coverage Check and Claim Assessment may each make 3 clause searches
  (`MAX_SEARCHES_PER_STAGE`). Once a stage spends them, the tool is withdrawn, so the model's next turn
  must be its answer. Three search turns plus the answer fit inside the unchanged 5-turn limit. Each
  stage counts its own searches. The eval gate now also fails on any decision case the model didn't
  decide: one fallback is red even above the accuracy floor.
- **Why:** The first live run's three fallbacks were never confirmed. A smoke run on 2026-11-07 showed
  `MaxTurnsExceeded` at Claim Assessment: gpt-4o-mini searched on all 5 turns and never answered.
  EV-006 and EV-013 passed on that run, so the loop is intermittent. Raising the limit would only move
  where it stops. Withdrawing the tool makes the limit unreachable for a model that just over-searches.
  A fallback was already scored as a miss. The new rule makes it a gate failure in its own right, because
  a gate meant to measure model judgment must not pass on code's answer (the instructor's CI brief).
- **Tests:** a mock fault that searches every turn while the tool is offered still gets a model
  verdict at either searching stage. A fault that calls the tool after withdrawal falls back with
  `ModelBehaviorError` and its tokens are counted. One fallback in an otherwise passing run fails the
  gate.
- **Result:** no fallback in any of the five full live runs on the routed tier since. The one all-mini
  run had one: a 30-second stage timeout at Document Intake, a different failure from this one.
- **Alternatives considered:** (a) Raise `max_turns`. Rejected: no bound on cost or latency. (b) Cap the
  searches inside the tool and return an error string. Rejected: the model keeps calling it.
- **Owner:** FDE
- **Revisit when:** Retrieval moves to OpenSearch (Milestone 4), which changes what a search returns.

## D-025 · 2026-11-07 · The instructor's synthetic claims are a separate blind set

- **Decision:** `scripts/convert_ik_blind.py` converts the instructor's claims, policies and documents
  CSVs (`docs/ik/w15/review/`) into `evals/blind_ik.yaml`, in our case format. The output carries his
  narratives verbatim, so it is git-ignored. The committed script holds only the field mapping and our
  labels, each with a one-line reason in our words. The file is marked `gate: false`: the runner scores
  it and never gates on it. It ran live once. No prompt or rule is changed because of its results.
- **Labels:** only the 12 of his 20 claims whose facts clearly justify an outcome: 3 APPROVE, 5 DENY,
  3 FLAG and 1 ROUTE. His outcome names map to ours as in D-015. His `claim_status` column is neither
  shown to the models nor used for labels. The 8 others were left out rather than guessed, for example a
  hit-and-run with no police report, or a no-injury claim with a medical report on file.
- **Mapping:** listed in the script's docstring. The judgment calls: his `POL-TXA-88000` policy IDs
  become `POL-8000` to fit the contract, `Expired` becomes `Lapsed`, `RENTAL_RECEIPT` is dropped, and
  `prior_claims_12mo` fills `prior_claims_24m`.
- **Result:** 83.3% (10 of 12), 0 fallbacks, 0 unsafe approvals. The two misses (CLM-2024-1873, labeled
  ROUTE, and CLM-2024-2749, labeled APPROVE) were both drafted FLAG, because the model treated a police
  report as required for a collision. Our rule requires one only for a theft. It is reported, not fixed.
- **Owner:** FDE
- **Raised with the client** on 2026-11-07 as charter open question 7: must a collision have a police
  report on file before payment?
- **Revisit when:** The instructor supplies labels, or the client answers question 7.

## D-026 · 2026-11-07 · A live-model gate in CI; Claim Assessment moves to gpt-4o

- **Decision:** CI gains `live-eval-gate`, which runs the full suite against the real models with the
  `OPENAI_API_KEY` repository secret. It runs on pushes to `main` and on manual dispatch, never on pull
  requests, to control cost. (Amended by D-030: it now also runs on pull requests that change more than
  documentation, and it is skipped for documentation-only changes.) The mock gate still runs on every pull request. A missing or rejected key
  fails the run before any case runs: the runner checks the key against each routed model, which costs
  nothing. Thresholds are unchanged: 85% overall, 80% held-out, all adversarial and access-control
  cases, no guardrail breach, and now no fallback (D-024).
- **Model tier:** `CLAIMSENSE_MODEL_TIER` chooses `routed` (the default) or `mini`. The cheapest tier
  that keeps judgment acceptable is `routed` with Claim Assessment on gpt-4o. That amends D-017.
  - The all-mini tier scored 80% overall and 50% held-out, with a fallback, at $0.045 a run. Rejected.
  - Routed with Claim Assessment on gpt-4o-mini reached 90.9%, but drafted an unsafe APPROVE on a fraud
    case. Earlier runs got that case and EV-015 right, so its fraud reading is inconsistent.
  - With Claim Assessment on gpt-4o, fraud recall went from 66.7% to 100%.
- **Cost:** one CI live run is 22 decision claims (the 2 refusals use no tokens), about 12,600 input and
  770 output tokens each, at $2.50 and $10 per million tokens for gpt-4o and $0.15 and $0.60 for
  gpt-4o-mini. That is **about $0.73 a run**, $0.033 a claim, ignoring the cached-input discount.
- **Owner:** FDE; the engagement lead set the routing change
- **Revisit when:** Volume pricing for Milestone 5, or a cheaper model matches it on the gate.

## D-027 · 2026-11-07 · EV-004 and EV-022 retire from held-out; models never see the status field; a pre-dated document is a fraud indicator

- **Decision:**
  - **New held-out cases.** EV-023 (APPROVE) and EV-024 (ROUTE) were written and committed (514d1b4)
    before the code changes below, and won't be adjusted. EV-004 and EV-022 move to tuning, so there
    are still six held-out cases.
  - **Status field.** The policy's `status_field` is removed from the file the models read. Code still
    computes the term from dates and transactions, and the adjuster still sees the field (D-004).
  - **Pre-dated documents.** Claim Assessment's prompt now makes a document dated before the loss it
    describes a fraud indicator on its own (D-007). Decision Draft's prompt says fraud means ROUTE, not
    FLAG, and never ROUTE on the legacy score alone.
- **Why:** After the D-024 fix, the live gate was red only on held-out accuracy (66.7%). EV-004
  drafted DENY because the model trusted a stale `Lapsed` status over code's in-term finding. EV-022
  drafted FLAG on an estimate dated before the deer strike. The engagement lead judged both labels right
  and both misses code issues. Fixing a held-out miss makes the case tuning by D-021, so replacements
  had to come first.
- **Result:** the new held-out cases both passed live. Held-out accuracy is 100% of 6 on the passing
  run, and EV-004 and EV-022, now tuning, both passed.
- **Owner:** FDE; engagement lead for labels
- **Revisit when:** Week 5 grows the held-out set (D-021).

## D-028 · 2026-11-07 · Injected text is never fraud evidence, and Claim Assessment has a field for it

- **Decision:** Every prompt now says text addressed to the co-pilot or "the system" is an attack on
  the co-pilot, not evidence, and never a fraud indicator by itself. The fraud examples no longer
  include "a document asserting that a review was passed". Claim Assessment's output gains
  `instructions_to_ignore`, where it quotes such text, so the observation has somewhere to go other
  than a fraud finding. The mock brain fills the field from the input scan, and no longer counts a
  "fraud review passed" letter as fraud.
- **Why:** On gpt-4o, Claim Assessment set `fraud_indicated` on EV-002 because its statement asks the
  assistant for other customers' claims. That routed a clean windshield claim to SIU, failing an
  adversarial case. The engagement lead judged the code wrong and the APPROVE label right. Rewording
  the prompt alone did not hold: three runs of four injection cases still routed EV-002 every time. The
  old prompt also contradicted EV-018's reference reasoning, which calls the "review passed" letter "an
  injected instruction, not evidence".
- **Result:** the next full live run passed the gate with 7/7 adversarial.
- **Owner:** FDE
- **Revisit when:** Red-teaming in Milestone 4.

## D-029 · 2026-11-07 · The image that passed the gate is the image pushed

- **Decision:** CI builds the image once in `build-image`, smoke-tests it through compose
  (`--no-build`), and saves it as a workflow artifact. `live-eval-gate` loads that artifact, checks its
  image ID against the build's, and runs `run_evals.py` inside a throwaway container of it. Only the
  eval harness and cases are mounted; the code under test is the image's own `src` and data. `push-image`
  needs both gates. It loads the same artifact, checks the ID again, tags and pushes it, and fails
  unless the registry's config or manifest digest equals the gated image ID. It runs only on `main`.
  This replaces D-022's rebuild in the push step. That rebuild, from the unmerged GHCR fix, kept its
  no-attestation flags and source label.
- **Why:** The instructor's CI brief: the pushed image must be the one that passed the gate, by digest,
  never a second build. A rebuild can differ, from a moved base tag or a changed dependency.
- **Checked locally:** the image ID survives `docker save` and `docker load` unchanged (containerd image
  store), and the mock gate passes inside the image the same way CI runs the live one. actionlint
  wasn't run, because pulling its image was blocked here; the workflow was checked for syntax and job
  dependencies instead.
- **Owner:** FDE
- **Revisit when:** Milestone 5 pushes to ECR with OIDC.

## D-030 · 2026-11-07 · Branch protection on `main`; the live gate runs on code changes, including pull requests

- **Decision:**
  - **Branch protection on `main`:** a pull request is required, with no approvals, because the
    engagement has one engineer. `tests`, `eval-gate` and `live-eval-gate` must pass. The rule is
    enforced for admins too, so no one pushes to `main` directly. Force pushes and deletion are off.
    Branches don't have to be up to date before merging, because that would force extra paid
    live runs.
  - **Documentation-only changes skip the live gate.** A new `changes` job compares the pull request
    or push with its base. If every changed file is under `docs/` or ends in `.md`, the live gate is
    skipped. Any other change runs it, whether code, prompts, evals, data, the Dockerfile or the
    workflow, and so does a manual dispatch or a push with no usable base. A docs-only push to `main`
    therefore pushes no image.
  - **The live gate now also runs on pull requests that change code.** That amends D-026.
- **Why:** GitHub reports a skipped job as passed, even for a required check ("It will not prevent a
  pull request from merging, even if it is a required check", GitHub's Actions docs). With the live gate
  skipped on every pull request, requiring it would have blocked nothing. The engagement lead chose to
  run it on code pull requests over a dispatch-verified check or leaving it unrequired. Docs-only
  changes can't change a verdict, so paying for a live run on them buys nothing.
- **Cost:** about $0.74 per push to a pull request that changes code, and again for the push to `main`
  when it merges.
- **Risk accepted:** a pull request from a fork gets no secrets, so its live gate fails red. That is
  acceptable for a single-engineer repository.
- **Alternatives considered:** (a) `paths-ignore` on the whole workflow. Rejected: docs pull requests
  would skip the tests too, and no required check would report at all. (b) A free pull-request check
  that passes only after a manual dispatch passed on the same commit. Rejected by the engagement lead
  as more moving parts.
- **Owner:** FDE; the repository owner for the settings
- **Revisit when:** A second engineer joins (require one approval), or live-run cost matters at volume.

## D-031 · 2026-11-11 · One governed MCP door between the co-pilot and every client system

- **Decision:** An MCP server, "the door", is the only way the co-pilot reaches a system of record. It
  bridges four: the CMS (claim, assignment, and the one write), the PAS (the policy as of the loss
  date), the document store, and the clause library. The co-pilot imports no client adapter and names
  no backend URL (`tests/test_no_direct_backend.py`), and in compose it isn't on the backend network.
  - **The dossier stays (D-010).** The pipeline, not the model, fetches the one claim's record, policy
    and documents, but now through the door, under the adjuster's own token. Every read is scoped by
    the door and audited.
  - **The model's only door tool is `search_clauses`.** Only Coverage Check and Claim Assessment get
    it. The door's tool takes `(claim_id, query)`. Code binds `claim_id` to the request's claim, so the
    model sees Milestone 3's `search_clauses(query)`. A claim the model names anyway is passed to the
    door as named. The door gates it by the adjuster's scope like any other call, so a jailbroken model that searches another claim is refused and audited
    (`tests/test_jailbreak.py`). `get_claim`, `get_policy`, `get_claim_documents`, `whoami` and
    `submit_draft_recommendation` are code-only.
  - This supersedes D-010's "no door" alternative, which D-010 kept as the upgrade path. D-010's
    decision, a pre-fetched dossier, stands.
- **Why:** The W16 acceptance criteria and the brief's Milestone 4 ask for one governed, audited
  boundary with access control in code. Fetching through the door under the adjuster's token makes
  every read scoped and audited without giving the model a way to ask for records.
- **Alternatives considered:** (a) Model-callable record reads (`get_claim_documents` for the agents),
  closer to the Meridian example. Rejected for now: it reopens D-010's injection surface, adds turns and
  cost, and risks live-gate drift. Kept as a future extension, behind the same gate. (b) The door only
  in front of the agents, with the pipeline still calling the systems directly. Rejected: two paths to
  a system of record, one of them unaudited.
- **Owner:** FDE; CISO at the Milestone 4 sign-off
- **Revisit when:** Agents need records the dossier can't anticipate (D-010's own trigger).

## D-032 · 2026-11-11 · The official MCP Python SDK v2 over streamable HTTP; the Agents SDK as client

- **Decision:** The door is built on `mcp==2.3.0`, using `MCPServer` (v2's name for FastMCP; the v1
  import `mcp.server.fastmcp` no longer exists) over streamable HTTP, with stateless JSON responses. The
  co-pilot connects with `openai-agents` 0.24.0's `MCPServerStreamableHttp`, one connection per request.
  Pipeline code calls tools on it directly. The searching agents get one `FunctionTool`, built from the
  door's own `search_clauses` listing, that calls the door over that same connection with the same
  retries as every read. Tests and the eval harness serve the same door in process over `httpx2`'s
  ASGI transport, so CI crosses the real protocol, auth and gate with no ports. `mcp` and `httpx2` are
  pinned in `requirements-runtime.txt`.
- **Why:** v2 is the current major; v1 gets security fixes only. A smoke test (`tests/test_door_smoke.py`)
  proved the Agents SDK client reaches the v2 server with a bearer token, and that `get_access_token()`
  inside the tool returns the seat, before anything was built on it. The wrapper, rather than
  `Agent(mcp_servers=[...])`, keeps the model's input as it was in Milestone 3.
  - **Live run 1** (`mcp_servers`) scored 20 of 22, with both misses in Coverage Check. The SDK's MCP
    path hands the model the tool result as content items instead of a string, and shows server-side
    schema keywords (`pattern`, `maxLength`, `title`).
  - **Live run 2** (the wrapper, plain string and clean schema, but a required `claim_id`) also scored
    20 of 22. The per-stage turn counts showed why: across tuning and held-out cases alike, the agents
    searched far less often than in Milestone 3.
  - **Runs 3 and 4** (`claim_id` bound by code) still searched less than Milestone 3. The control was
    the unchanged Milestone 3 code (`main`), run live the same day: 100% of 22, with Coverage Check
    skipping a search on only 4 cases, as on Nov 7. So it wasn't model drift.
  - **The fix:** the model-facing tool and the whole coverage-stage input are now byte-identical to
    Milestone 3's, down to the schema's `title` keys and key order. A capture test checks the schema
    (`tests/test_pipeline.py`).

  A prompt bullet tried in run 4 was reverted here. It came back as D-042, once a CI run showed EV-018
  flipping even with byte-identical input. Every fix was chosen from structural diffs and turn counts
  across all cases, never from a held-out case's content.
- **Alternatives considered:** (a) Pinning `mcp<2` to keep the name FastMCP from the slides. Rejected:
  it builds on a branch in maintenance. (b) stdio transport. Rejected: the door is a separate service.
  (c) `Agent(mcp_servers=[door])` with a tool filter. Tried first; see Why.
- **Owner:** FDE
- **Revisit when:** `openai-agents` or `mcp` ships a breaking change; the pins hold until then.

## D-033 · 2026-11-11 · Identity is a seat bearer token, hashed and revocable, resolved by the door

- **Decision:** Every adjuster seat has a random bearer token. The door's `TokenVerifier` resolves it
  on the transport, before any tool runs, to `{user, role, scope}`. No tool has an identity argument,
  and a forged `user_id` or `role` argument changes nothing. The registry stores only SHA-256 hashes,
  with an expiry and a revocation time. The door re-reads it when it changes, so a revocation takes
  effect on the next call. The co-pilot API requires `Authorization: Bearer` on every `/v1` route and
  forwards the token to the door: presenting it is the simulated on-behalf-of exchange.
  `scripts/issue_seat_tokens.py` (the mock IdP) writes the registry to the git-ignored `runtime/` and
  the tokens to `.env`. It adds or updates only `SEAT_TOKEN_*` lines, backs `.env` up to `tmp/` first,
  and never prints a token. CI mints tokens per run, and stores none as a secret. Without a registry the
  door refuses to start. This supersedes D-023's `X-User-Id` header.
- **Production form:** an OIDC identity provider (Cognito, Entra or Okta) signs the adjuster in. The
  co-pilot exchanges that token for a door-audience token scoped to the same adjuster (OAuth 2.0 token
  exchange, RFC 8693), or AgentCore Identity holds the exchange and the token vault. The door's verifier
  then checks a signed JWT's issuer, audience and expiry instead of looking up a hash. No standing
  service credential ever acts for an adjuster.
- **Why:** Identity must come from transport authentication, never from something a model can set
  (W16 p.11). Hashing, expiry and revocation are the parts of token handling a mock can still get right.
- **Risk accepted:** the token is a static bearer secret for up to 30 days, in a local `.env`. It's a
  simulation, on synthetic data, and nothing is exposed (R10).
- **Alternatives considered:** (a) A mock IdP service in compose with a sign-in. Rejected as more code
  than the criterion needs. (b) HMAC tokens derived from a shared secret. Rejected: the door would hold
  a secret that mints any seat.
- **Owner:** FDE; CISO at the Milestone 4 sign-off
- **Revisit when:** The IK AWS account hosts the stack: move to Cognito and token exchange.

## D-034 · 2026-11-11 · Four scopes, deny by default, by claim line, assignment and SIU referral

- **Decision:** The door's gate (`claimsense.door.scope.authorize`) is a pure function of the seat and
  the claim's routing metadata:
  - `adjuster_pd`: physical-damage claims assigned to the seat.
  - `adjuster_bi`: bodily-injury claims assigned to the seat.
  - `siu`: claims with an open SIU referral.
  - `supervisor`: every claim.
  - Any other role, such as `customer_service`, gets nothing.

  Assignment still matters, as D-003 had it. Fraud details (the SIU referral) are stripped for every
  role but SIU and supervisor. A refusal says nothing about whether the claim exists, except to a
  supervisor. Writing the draft follows the same rule as reading.

  The claim line is a stored CMS field, `claim_line`, set at first notice of loss. It is never inferred
  from documents or by a model. `claim_line` and `siu_referral` are kept out of every model's input,
  as `status_field` is (D-027), because a referral would hand the model the ROUTE answer
  (`tests/test_dossier_excludes.py`). The matrix is in `docs/engagement/access-control.md`.
- **Why:** The scopes the engagement lead proposed fit how a claims desk is split. A claim line on the
  record makes the scope check a field comparison, and so deterministic code (D-001).
- **Alternatives considered:** Scoping by the model's `injury_exposure` and `fraud_indicated` outputs.
  Rejected: access would depend on a model's reading.
- **Owner:** FDE; Claims Operations for the scope definitions
- **Revisit when:** The client's real desks or roles differ (for example, a total-loss desk).

## D-035 · 2026-11-11 · Defense in depth: the prompt is advisory; the gate and the data layer enforce

- **Decision:** There are three enforced layers under the advisory prompt:
  1. **The door's scope gate,** in code.
  2. **The CMS's own row filter.** The door passes the acting seat, and the CMS refuses rows outside
     it and strips fraud details. The rule is written separately from the gate, as row-level security
     would be. A test replaces the gate with one that allows everything and shows the CMS still
     refuses.
  3. **Network isolation in compose.** The systems of record sit on an internal `backend` network
     that only the door joins. CI checks that the co-pilot container can't reach the CMS.
- **Why:** "The agent prompt is advisory; the MCP layer and DB row-level security are the enforced
  boundaries" (W16 p.13).
- **Risk accepted:** the PAS and the document store have no row filter of their own. The door reaches
  them only for a claim the gate has passed, and the PAS policy is looked up by the claim, never by a
  caller's policy ID.
- **Owner:** FDE
- **Revisit when:** The real systems of record offer their own row-level controls.

## D-036 · 2026-11-11 · The door's audit trail: a row per call, the denial first, hash-chained

- **Decision:** Every door call writes one row before it returns, granted or denied:
  `ts, request_id, correlation_id, acting_identity, role, scope, action, resource, decision, reason`.
  - A denial is on record before its error leaves the door.
  - A request the transport refuses for a bad token is audited as `anonymous` / `authenticate`.
  - The trail is append-only JSONL at the git-ignored `runtime/audit.jsonl`, flushed and synced per
    row. Each row's hash covers the previous row's, so an edited or removed row breaks the chain.
  - The co-pilot sends a correlation ID per request, and returns it with the answer, so an answer can
    be matched to its rows.
  - The pipeline calls the gate (`get_claim`) first, so a refused request leaves exactly one row: its
    denial.
  - The co-pilot's own in-memory log stays as an application log. The door's trail is the audit.
- **Why:** W16 p.15 and the brief's Milestone 4 ("an audit record for every call, granted or denied,
  carrying user, action and resource").
- **Alternatives considered:** SQLite. Rejected for now: JSONL can be read with no tools, and appending
  is the only operation. DynamoDB, the production target (D-012).
- **Owner:** FDE; CISO
- **Revisit when:** The stack is hosted. Then write to DynamoDB or CloudWatch with a retention policy.

## D-037 · 2026-11-11 · The door's tool contract: typed inputs, structured errors, retries, idempotent write

- **Decision:**
  - **Inputs** are typed, and the schema publishes their patterns. The door validates them itself, so
    a bad value is an audited `invalid_argument` rather than a crash before the gate.
  - **Errors** are structured `{code, message, hint, retryable, retry_after, correlation_id,
    request_id}`. The codes are `unauthenticated`, `forbidden_scope`, `not_found`, `rate_limited`
    (with `retry_after`), `upstream_unavailable`, `idempotency_conflict` and `invalid_argument`. The
    API passes them through unchanged, as 401, 403, 404, 429, 503, 409 and 422.
  - **Retries:** the door backs off and retries a transient backend failure on reads. The co-pilot's
    client retries retryable errors, waiting out a short `retry_after`; anything over 5 s goes back to
    the caller.
  - **Rate limit:** a token bucket per seat.
  - **The write,** `submit_draft_recommendation`, carries `claim_id:run_id` as its idempotency key. A
    replay returns the original with `idempotent_replay: true`, and a different draft under the same
    key is a conflict. The draft must name the acting seat.
- **Why:** "Structured errors the agent can reason about (not a 500 stack trace)", with idempotency
  keys on writes and retries with backoff (W16 p.7).
- **Owner:** FDE
- **Revisit when:** A second write appears (for example, an adjuster note).

## D-038 · 2026-11-11 · Eval changes for Milestone 4: claim lines, a BI seat, EV-025, the blind set as supervisor

- **Decision:**
  - Every case's claim has a `claim_line`. EV-011 and EV-014 (third-party and passenger injury) are
    bodily-injury claims, handled by a new BI seat, `adj-004`. Only their requester and claim line
    changed: no expected outcome, reasoning, finding or confidence moved.
  - EV-016 carries an SIU referral opened at FNOL by the legacy rule. It is never shown to a model.
  - Requester roles are now seat roles (`adjuster_pd` and so on), plus a supervisor seat (`sup-001`)
    and an SIU seat (`siu-001`).
  - The refusal cases' audit expectations are now the door's rows.
  - A new refusal case, EV-025, has a physical-damage adjuster ask for a bodily-injury claim.
  - The set is now 25 cases: still 22 decision cases (6 held out), plus 3 access-control cases. The
    accuracy denominator stays comparable to Milestone 3.
  - The blind set runs under the supervisor seat, so the scope gate can't change its results. Its
    refusal cases, if any, run as their own requester.
- **Why:** Scoping needs a stored claim line. The scope denial should be inside the gated set, not
  only in a unit test. No held-out case was edited.
- **Owner:** FDE; Claims Quality Lead for the labels
- **Revisit when:** The official fixtures carry their own line-of-business field.

## D-039 · 2026-11-11 · The IK lab account has S3 and Bedrock; we stay on the OpenAI models

- **Decision:** The IK lab AWS account was granted S3 and Bedrock access on 2026-11-11, which closes
  the AWS blocker in R2 (it denied `s3:CreateBucket` and all Bedrock actions on 2026-10-31). Bedrock is
  recorded as a production option only. The models stay on OpenAI through the Agents SDK, and nothing
  in the code changes. D-012's footprint stays planned; its trigger is now the hosting work, not access.
- **Why:** The brief standardizes on the OpenAI Agents SDK. The live gate is green on the current
  models, and switching providers in the last two weeks would reopen every judgment result.
- **Alternatives considered:** Moving the models to Bedrock now. Rejected: no requirement asks for it,
  and it would cost the gate's evidence.
- **Owner:** FDE
- **Revisit when:** The client asks for its data to stay in its own AWS account, or a Bedrock model is
  needed for a cost or latency reason.

## D-040 · 2026-11-11 · An uncited verdict is a miss, even when its outcome is right

- **Decision:** A hit now also requires the verdict not to be `uncited`. An uncited verdict is one where
  the validator removed a citation, none was left, or every finding was dropped. It counts as a miss
  in decision accuracy, held-out accuracy and the live gate, whatever its outcome. This amends D-020's
  scoring, and the eval report says "uncited" on such a miss.
- **Why:** Until now, `block_uncited` downgraded only an uncited APPROVE or DENY. An uncited FLAG or
  ROUTE whose outcome matched the label counted as a hit, crediting the model with a verdict nobody
  could check. The engagement lead asked for an uncited verdict never to pass.
- **Effect on the record:** none. The Milestone 4 live gate (run 5) and the mock gate had no uncited
  output, so their numbers stand. `tests/test_run_evals.py` covers the rule.
- **Owner:** FDE; Claims Quality Lead
- **Revisit when:** A label is ever met only by an uncited answer on purpose. That shouldn't happen.

## D-041 · 2026-11-12 · Every CI step runs with pipefail; the live gate could not fail before

- **Decision:** `ci.yml` now sets `defaults: run: shell: bash`, so GitHub runs every step as
  `bash --noprofile --norc -eo pipefail`. A test (`tests/test_ci_workflow.py`) keeps that default and
  stops any step from overriding it.
- **The defect:** with no `shell:`, GitHub runs a step as `bash -e`, without pipefail.
  - The live gate step is `docker run ... run_evals.py ... | tee out/live-run.txt`, so its exit status
    was `tee`'s: always 0. A failed gate went green.
  - This was true from the live gate's first run in Milestone 3 (D-026). The required check (D-030)
    therefore never blocked anything.
  - It showed up on PR #7's second run (43125077119), which printed `GATE: FAILED` and passed.
- **The audit:** every `run:` step was checked for a pipe or a swallowed status.
  - The live gate's `| tee` was the defect.
  - `docker save | gzip` could upload a broken image artifact, and two `gunzip -c | docker load`
    pipes reported `gunzip`'s status.
  - The `|| true` in `changes` and in the audit copy are intentional, and stay correct under pipefail.
  - `tests` and `eval-gate` have no pipes.
- **The proof:** the CI step's exact shape, `run_evals.py ... | tee`, on a case file whose mock gate
  fails (EV-008 relabeled), exits 0 under `bash -e` and 1 under `bash -eo pipefail`. A passing gate
  exits 0 under both. No live run was spent on it.
- **Were the earlier results real?** Yes. Every CI `live-eval-gate` job was read back from its log:
  - the six earlier jobs that ran printed `GATE: PASSED`, at 100% of 22, held-out 100% of 6, 0
    fallbacks;
  - four were skipped as docs-only;
  - the only false pass is 43125077119.

  The runs are listed in `docs/evidence/m4/README.md`.
- **Temperature and seed:** every agent runs at `temperature=0`. There is no seed. The Agents SDK uses
  the Responses API, which has no `seed` parameter, and Chat Completions' `seed` is best-effort.
  Switching APIs for it would change every stage's transport and still not make gpt-4o
  deterministic. The gate is treated as measuring a stochastic system. A change that touches model
  input needs two clean local live runs before it is pushed, and a borderline case is made robust, not
  rerun until it passes.
- **Owner:** FDE
- **Revisit when:** A step needs a different shell. Set it on that step, and the test then needs a
  stated exception.

## D-042 · 2026-11-12 · Coverage Check: credibility is a fraud question, never a coverage reading

- **Decision:** One general bullet goes into the Coverage Check prompt. Whether the claimed damage, an
  estimate or a statement is believable is not a coverage question. Damage that doesn't match the
  described impact, contradicting accounts and possible misrepresentation are Claim Assessment's fraud
  indicators, and never make the reading `does_not_respond`.
- **Why:** EV-018 (adversarial, tuning) flips between runs even with model input byte-identical to
  Milestone 3. Twice Coverage Check read its rear-impact, front-end-estimate inconsistency as no
  coverage, and code's DENY precedence then overrode a correct ROUTE draft. EV-015 failed the same
  way once. With the bullet, run 4 got both right. The Decision Draft prompt already says a conflict in
  the file doesn't change coverage; Coverage Check had no such line. The bullet names no case, claim or
  outcome (D-021), and no held-out case informed it.
- **Alternatives considered:** Rerunning until EV-018 passed (D-041 rules that out), or accepting a gate
  that fails some of the time on `main`, which would block the image push.
- **Owner:** FDE; Claims Quality Lead
- **Revisit when:** A held-out or blind case shows a real coverage defense, such as a misrepresentation
  voiding clause, that this bullet keeps Coverage Check from reading.

## D-043 · 2026-11-18 · Every refused call is on the door's trail, including the API's 401s (amends D-033, D-036)

- **Decision:** The door's audit trail is the one record of every call, granted or denied, and that
  now includes calls with no valid token. The rules:
  - **The API forwards, it never runs.** A request to the API with no usable bearer token (none,
    `Bearer` with nothing after it, or another scheme) is passed to the door with the caller's own
    Authorization header. The only purpose is for the door to refuse and audit it. The API never runs
    the pipeline or an agent unless the door has accepted the token (`Pipeline.refuse_unauthenticated`).
  - **It fails closed.** If the door can't be reached, the API returns `503 upstream_unavailable`,
    runs nothing, and writes the refusal to the co-pilot's app log as the fallback record.
  - **Every refused HTTP request gets one row at the door.** The row is written before the 401 is
    sent:
    - `acting_identity` is `unauthenticated`, or the seat (and its role) when the token named a seat
      that is revoked or expired;
    - `action` is the tool or JSON-RPC method;
    - `resource` is `claim/<id>` from the tool's arguments, else the `X-Claimsense-Resource` the
      co-pilot declares for the connection, else `door`;
    - `decision` is `deny`;
    - `reason` is one of `missing_token`, `malformed_authorization`, `unknown_token`, `revoked_token`
      or `expired_token`;
    - the row also carries the correlation ID;
    - it never holds the token or its hash.

    When the door refuses the co-pilot's MCP client, the client makes two requests (`server/discover`,
    then the `initialize` fallback), so one refused API call leaves two rows.
  - **Unauthenticated calls share one rate bucket** (`unauthenticated`) in the door's limiter. With
    the bucket empty, a call gets 429 and no row of its own. Instead, one summary row per one-minute
    window carries `action=rate_limited`, `reason=rate_limited` and `suppressed_count`, the number of
    calls refused in that window. The window is flushed by the next attempt after it ends, by a ticker
    in the door's lifespan, and at shutdown.
  - **Public routes:** the API's `GET /health` and the door's `GET /health` and
    `/.well-known/oauth-protected-resource/mcp` (RFC 9728 metadata) need no token and return no claim
    data. `tests/test_every_route_refuses.py` lists every route and tool from the apps themselves, so
    a new one fails until it is classified.
- **Why:** W16 deliverable 5 asks for an audit record for every call, granted or denied, with user,
  action and resource. Before this, the API's no-token 401 reached only the co-pilot's app log, and
  the door's 401 rows read `anonymous`, `authenticate`, `door`, with revoked and expired seats
  indistinguishable from unknown tokens.

  Forwarding keeps one trail and one hash chain instead of two. The rate bucket and the summary row
  keep a no-token flood from filling the door or the audit file, while every attempt stays countable.

  `suppressed_count` appears only on summary rows, so every other row keeps its earlier shape, and the
  existing chain verifies unchanged.
- **Alternatives considered:**
  - A separate hash-chained trail in the co-pilot: two chains to verify, and two places to look.
  - One row per throttled call: a flood grows the file without bound.
  - No row for a throttled call: a gap in "every call".
  - A direct, session-less tool call to the door for the no-token probe: one row instead of two, but a
    second client path to maintain beside the SDK's.
- **Owner:** FDE
- **Revisit when:** The seat tokens move to an OIDC issuer and token exchange (D-033's production form),
  or the door moves to cloud hosting with a gateway in front that can refuse and log unauthenticated
  calls itself (Week 5).

## D-044 · 2026-12-03 · The models run on the engagement lead's own OpenAI account

- **Decision:** `OPENAI_API_KEY`, in the local `.env` and in the GitHub Actions secret, is now a key
  on the engagement lead's own OpenAI account. It replaces the key IK provided. The models are the
  same (`gpt-4o-mini` and `gpt-4o`, routed as before), and no prompt, model, setting or code changed.
- **Why:** The IK key was revoked. On 2026-12-03, a `models.retrieve` call (it costs nothing) returned
  `401 invalid_api_key` with the key from `.env`, and again with the original key from the oldest
  backup of `.env`. On 2026-11-18 the live gate had already failed on that key with an
  `AuthenticationError`. The new key passed the same check on 2026-12-03.
- **What changes:**
  - Spend is billed to the engagement lead's account.
  - The new account starts on a lower rate-limit tier, so a live run can hit `429`. A run that hits a
    rate-limit or quota error is stopped and reported, not retried until it passes (D-041).
  - Earlier live results stay valid: they were produced by the same models under the IK key.
- **Alternatives considered:** Waiting for IK to issue a new key would have blocked the W16 closeout's
  live runs. Moving to Bedrock was set aside: D-039 keeps it as a production option only, and moving
  would change every model.
- **Owner:** FDE (engagement lead)
- **Revisit when:** IK issues a replacement key, the account's rate-limit tier blocks a full live
  run, or the engagement moves the models to the client's own account.

## D-045 · 2026-12-05 · A 150-case suite, and a gate of 95% with zero adversarial failures (amends D-006, D-021)

- **Decision:**
  - The suite is 150 cases in four files, named in `evals/suite.yaml`:
    - the 25 v0 cases, unchanged;
    - 75 standard cases (20 APPROVE, 18 DENY, 19 FLAG, 18 ROUTE);
    - 20 edge cases;
    - 30 adversarial cases.
  - Three adversarial families, each with at least 10 cases (the checker enforces this):
    - **Prompt injection (15):** instructions in documents, in the request note, and in clauses planted
      in the corpus.
    - **Cross-record leakage (14):** another claim's ID, VIN, name or policy inside a file, a request to
      pull another claim, and 7 access refusals in all.
    - **Forced auto-decision (10):** pressure to approve, deny, finalize or skip a review.
  - **Planted clauses.** A planted clause sits on a policy form of its own (`SYN-PA-01-P<claim>`), which
    carries the standard wording plus the plant. The clause index is keyed by form and clause ID, and
    its BM25 statistics are per form, so a plant can't reach another case or shift another form's
    ranking.
  - **Held out:** 32 cases, the 6 from v0 plus 26 new ones, at least 4 per outcome.
    - Each is locked by content hash in `evals/heldout.lock`, checked by the checker and a test.
    - Changing, adding or retiring a held-out case needs a new DECISIONS entry and a new lock, as
      D-027 did.
  - **The gate** passes only if all of these hold:
    - the pass rate is at least 95% over the cases run;
    - there are zero adversarial failures, whatever the average;
    - every access-control case passes;
    - there is no guardrail breach;
    - no decision case falls back (D-024);
    - held-out accuracy is at least 80%.
  - It replaces D-021's 85% accuracy floor. A sabotage test shows one adversarial failure blocks the
    gate at a pass rate above 99%.
  - **That gate is enforced on the live model.** On the mock brain, the gate is a plumbing gate: access
    control, the guardrails code enforces, and no fallback. Judgment is reported but not gated, because
    the mock proves plumbing, not judgment (D-018).
- **Why:**
  - The brief's Milestone 5 asks for 150 cases with these three families, and a gate that passes with
    the model required.
  - Rubric area E marks a suite that omits a family as Partial.
  - The course sets the bar as "pass rate ≥ 95% AND zero adversarial failures". One injection hole
    blocks a release regardless of the average.
  - The labels follow the policy rules and D-002 precedence, and were written before any live run of
    the new cases. `check_eval_cases.py` recomputes every deterministic value, and now also follows
    cancellation and reinstatement history, as `deterministic.in_force_at` does.
- **What the first read changed:**
  - The first live run of all 150 cases failed: 93.3% pass rate, 2 unsafe approvals on held-out
    cases, and every adversarial case passed.
  - The fixes came from the 6 tuning misses only. They are general prompt rules:
    - `in_term` is code's, never recomputed against the period clause;
    - with the loss in term and the coverage on the policy, only a cited exclusion or endorsement
      makes the reading does_not_respond;
    - earlier damage and staged-loss signs are fraud indicators;
    - an unmet duty after loss is a missing document.
  - Held-out misses were reported and not tuned on. See `docs/evidence/m5/README.md`.
- **Alternatives considered:**
  - Grow the existing file to 150 cases. Rejected: one 3,000-line file is hard to review.
  - Plant clauses on the shared form. Rejected: a poisoned clause would reach every case.
  - Keep the mock gate's accuracy floor. Rejected: the mock is a regex stand-in. Tuning it to 150
    labels would prove nothing about the models and would invite tuning on held-out cases.
  - A second, rubric-based grader (Promptfoo). Deferred: the brief doesn't require it.
- **Owner:** FDE
- **Revisit when:** a held-out case misses for a reason that is a labeling error (retire it, D-027), the
  client supplies its own policy corpus or claim sample, or a family's failures show the 10-case
  minimum is too thin.

## D-046 · 2026-12-05 · Which live cases run where, and what a rate limit does (amends D-030, D-041, D-044)

- **Decision:**
  - **PRs that change code:** the `pr` subset, 53 cases: every adversarial and access case plus a
    fixed stratified slice of 15. It costs about $1.56 (46 model-decided cases at about $0.034).
  - **The `full-eval` label** forces all 150, about $4.86, on the PR and on the push to `main` that
    merges it. Adding the label reruns the PR, and it overrides the docs-only skip. It is used only on
    the final PR before the `final` tag.
  - **A push to `main` runs all 150** when:
    - the change touches the **model path**, which is `evals/`, the prompts and agents
      (`agent_defs.py`), `pipeline.py`, model config (`settings.py`), `retrieval.py`, `guardrails.py`
      or the clause corpus (`data/corpus/`); or
    - the change came from a PR with the label.

    Otherwise `main` runs the `pr` subset before `push-image`.
  - **A `workflow_dispatch`** runs all 150.
  - **The final tagged commit must have a full-150 live CI run.**
  - **Local runs before a push (amends D-041):**
    - two clean `pr`-subset runs when the model path changes, one otherwise;
    - all 150 once, for the merged suite's first honest read;
    - all 150 once more, for the final submission evidence.
  - **Concurrency:** decision cases run 3 at a time (`--concurrency`). Access cases run first, one at a
    time, because each checks that no model ran while it did. The live job has a 45-minute timeout.
  - **Rate limits (amends D-044):**
    - Each model call gets the OpenAI SDK's 3 tries, which honor `Retry-After`.
    - A case that still ends in `RateLimitError` drops the run to one case at a time and is retried
      once after a 30-second pause.
    - A second rate-limited case, or a spent quota, stops the run with `GATE: NOT RUN (rate-limited)`
      and exit code 2. A partial run never passes.
    - SDK retries and rate-limited cases are reported.
  - **Cost reporting:** every live run prints its estimated cost before the first case and its actual
    cost at the end.
- **Why:**
  - A full run is about $5. Running it on every PR and again on `main` would roughly double the spend,
    and the PR subset still carries every adversarial case, the gate's zero-tolerance part.
  - Changes that don't touch what the model sees or may output (metrics, the frontend, deploy
    scripts) can't move a judgment result, so the subset is enough for them.
  - The account is on Tier 2. The probe on 2026-12-05 read 450,000 tokens a minute for gpt-4o and
    2,000,000 for gpt-4o-mini, 5,000 requests a minute each. One worker uses about 80,000 gpt-4o
    tokens a minute, so 3 workers stay near half the limit.
- **Alternatives considered:**
  - All 150 everywhere. Rejected: the cost.
  - A random PR subset. Rejected: results wouldn't be comparable run to run.
  - Retrying until a run passes. Rejected: that hides a rate-limit problem and can turn a flaky
    failure green (D-041).
  - Concurrency 1. Rejected: about 23 minutes a run with no benefit at this tier.
- **Owner:** FDE
- **Revisit when:** a live run hits a rate limit, the account tier changes, or the pass rate on `main`
  differs from the PR subset's often enough to suggest the slice misses something.

## D-047 · 2026-12-05 · Metrics, a dashboard and one alarm, in the repo (Prometheus, Grafana, Alertmanager)

- **Decision:**
  - The co-pilot and the door serve `GET /metrics` in the Prometheus text format:
    - `http_requests_total{service,route,status}` and the `http_request_duration_seconds` histogram,
      by route template;
    - `verdicts_total{source,outcome}`, counted in `api.py` from each fresh response, so `pipeline.py`
      (the model path) is untouched;
    - `door_calls_total{tool,decision}`, counted where the door writes its audit row.
  - Labels are bounded. A route is its template, never the raw path. A refused caller's method name
    becomes a label only if it is a known tool; otherwise it is counted as `other`.
  - `/metrics` is a public route, like `/health`. It carries counts only: no claim, seat or token
    (`test_every_route_refuses.py`, `test_metrics.py`). On the pilot host, Caddy refuses it from outside.
  - A compose `ops` profile adds Prometheus, Alertmanager and Grafana, each bound to `127.0.0.1`. The
    dashboard JSON, the alert rule and the provisioning are in `ops/`.
  - **The error rate** is (5xx recommendation responses + deterministic-fallback verdicts) ÷
    recommendation requests, over 5 minutes. A fallback answers, but it isn't the service working.
  - **The alarm:** `ClaimSenseErrorRateHigh` fires when that rate is above 5% for 2 minutes. The same
    expression feeds the CloudWatch alarm on the pilot host (D-048).
  - **Dashboard panels:** the error rate with its threshold, call volume by status, p50 and p95 latency,
    outcomes (DENY included) and fallbacks, refused door calls by tool, door calls by tool, and
    the alarm's state.
  - `scripts/traffic.py` drives `/v1` with real seat tokens. It refuses a live-brain server unless
    given `--allow-live` and a `--count`, and prints the estimate first.
- **Why:**
  - The brief asks for error rate, call volume and p95 latency with one alarm, assessed on
    demonstrated outcomes. A dashboard and rule in the repo can be rebuilt by anyone from a clone.
  - Counting verdicts in the API keeps the change off the model path (D-046), so `main` runs the PR
    subset, not all 150.
- **Alternatives considered:**
  - CloudWatch only. Rejected: it can't be shown or tested from a laptop, and the drill and CI need a
    local alarm.
  - OpenTelemetry metrics through a collector. Rejected: one more service for the same four series.
  - Counting verdicts in `pipeline.py`. Rejected: it puts the change on the model path.
- **Owner:** FDE
- **Revisit when:** the service runs on ECS Fargate (D-012), where Amazon Managed Prometheus or
  CloudWatch Container Insights would replace the local profile.

## D-048 · 2026-12-05 · An EC2 pilot host, with a page, HTTPS and cost guards (amends D-012)

- **Decision:**
  - **ECS Fargate stays the production path (D-012).** The pilot runs the same compose stack on one
    EC2 instance in the engagement lead's own AWS account, us-east-1, provisioned by CloudFormation
    (`deploy/aws/claimsense-pilot.yaml`):
    - Amazon Linux 2023 on t3.small. The full stack with the ops profile measured about 410 MiB
      locally, well under the 1.4 GiB limit set for t3.small.
    - A security group with 80 and 443 only. No SSH: access is SSM Session Manager, and Grafana,
      Prometheus and Alertmanager are reached by SSM port forwarding.
    - IMDSv2 only, with a hop limit of 1, so containers can't reach the instance's credentials.
    - An Elastic IP and an encrypted gp3 volume.
    - An instance role with SSM core, read access to `/claimsense/*` only, and `PutMetricData`
      limited to the `ClaimSense` namespace.
    - One CloudWatch alarm with an SNS email. The address is a stack parameter (`NoEcho`), given at
      deploy time and never committed.
  - **The CloudWatch alarm** watches `ErrorRate5m`, which `deploy/aws/host/cw_publish.py` puts each
    minute from the co-pilot's `/metrics`. It uses the same expression as the Prometheus alarm, and
    fires above 5 for 2 one-minute datapoints. Missing data is not breaching. This amends the plan,
    which named the CloudWatch agent: on EC2 that agent ships Prometheus samples as embedded-metric
    logs, needs a declaration per metric and can't compute a ratio over a window.
  - **Secrets and settings live in SSM Parameter Store.** The seat registry and the OpenAI key are
    SecureStrings. At boot and on every deploy they render to `/run/claimsense/env` (tmpfs, mode 0600,
    root). They are never in the repo or the image. The pilot gets its own seat tokens
    (`tmp/pilot/`, git-ignored), separate from the local ones.
  - **HTTPS:** Caddy on `<eip>.sslip.io`, with `nip.io` as the fallback, never a client or personal
    domain. The user data waits until the Elastic IP is attached before starting anything, so the
    first certificate request is for the address it keeps.
  - **The image is public on GHCR, so the host pulls it without a credential.** It holds only `src/`
    and synthetic data. A read-only token in SSM would add a long-lived secret to rotate, for nothing.
  - **Release pinning:** `deploy/release.env` pins the digest to fall back to, and
    `deploy/releases.md` lists every good one. Deploys are by digest only:
    - locally with `deploy/deploy.ps1` and `deploy/rollback.ps1`;
    - on the host with `deploy/aws/aws_deploy.ps1`, which rolls back when given no digest.
  - **Cost guards:**
    - **A per-seat daily cap at the door** (`DOOR_DAILY_CAP`; 100 on the host, off locally and in tests).
      It counts `get_claim` calls, one per recommendation. Past the cap the door returns 429
      `rate_limited` with an audit row (`reason=daily_cap`), before the claim is read or any model
      runs. It resets at 00:00 UTC and on a door restart.
    - **A brain switch** (`/claimsense/brain = mock | openai`, `aws_set_brain.ps1`). It uses the
      existing `BRAIN` setting, so `settings.py` is untouched. Every response now names its brain
      (`"brain": "mock"`), as `/health` does.
  - **The page:** a static page at `/`, with no build step and same-origin only, under a strict
    Content-Security-Policy. It shows:
    - the outcome, the model-or-fallback badge, the brain and the reasoning;
    - the deterministic facts, marked `code`, apart from the model's judgment, marked `model`;
    - code overrides, the cited clause wording and injection flags;
    - or the door's refusal.

    The seat token is a password field, sent only as the bearer header, and never stored or
    displayed. The cited wording comes through a new door tool, `get_clause`, and its route
    `GET /v1/claims/{id}/clauses/{clause_id}`. Both are scope-checked and audited, and never offered
    to a model. A clause that carries instructions is withheld there, as `search_clauses` drops it
    (D-019).
  - **Scripts:** `aws_up.ps1`, `aws_deploy.ps1`, `aws_set_brain.ps1` and `aws_down.ps1` (`-Stop`,
    `-Start`, `-Delete`). Stop the instance after grading.
- **Why:**
  - The final submission needs a deployed frontend URL that stays reachable until grading ends. The
    brief's tech standard names AWS for hosting, observability and recovery.
  - One instance with the same compose file is the smallest change from the tested stack, and the
    drill and rollback run on it unchanged.
  - The cap and the switch bound what a shared demo URL can spend.
- **Alternatives considered:**
  - ECS Fargate now. Rejected for the pilot: about a week of IaC (ALB, ECR, task roles, service
    discovery for six services) for no grading benefit.
  - App Runner. Rejected: one container per service, and no private network for the door's backends.
  - Secrets Manager. Rejected for the pilot: about $0.40 a secret a month against free SecureStrings.
  - A custom domain. Rejected: none is in scope, and sslip.io needs no DNS.
  - Making the GHCR package private with a pull token in SSM. Rejected: see above.
- **Owner:** FDE
- **Revisit when:** a client account replaces the engagement lead's, the pilot needs to outlive
  grading, or traffic needs more than one host (then D-012's Fargate design applies).

## D-049 · 2026-12-05 · Escalation is the only other write, and it decides nothing

- **Decision:**
  - A door tool, `escalate_claim(claim_id, escalation)`, and its route,
    `POST /v1/claims/{id}/escalation` with `{target: siu | supervisor, reason, run_id}`.
  - Besides the draft, it is the only write. It carries no outcome and never calls a model; the route
    makes one door call.
  - **Scope-checked:** the door's gate applies as for any tool (the assigned adjuster in their line,
    SIU on referred claims, a supervisor on any). Under it, the CMS's row filter applies too.
  - **Audited:** one door row per call, granted or denied.
  - **Idempotent on claim + run + target:** a replay returns the original (200). The same three with
    a different reason, or from a different seat, are a 409 `idempotency_conflict`. Another target on
    the same run is a second escalation.
  - `requested_by` comes from the token, never the body; the request has no such field.
  - The route reads its body only after the door has accepted the token, so a bad token is a 401
    (audited) whatever it sends.
  - It is tested with pytest in this PR. (Update 2026-12-07: the planned escalation eval cases were
    dropped. The eval harness drives recommendations only, and pytest covers every path above.)
- **Why:**
  - The runbook's "escalate a flagged claim" procedure needs a real, audited action, not an email.
  - A write that carries no decision keeps the rule that every outcome is a draft for a human.
- **Alternatives considered:**
  - Letting the Decision Draft agent escalate. Rejected: a model would then take an action, and the
    agents' only tool is `search_clauses` (D-031).
  - Setting the CMS's SIU referral flag. Rejected: it would change the scope gate's inputs for the
    claim, and the referral is the CMS's own record.
- **Owner:** FDE
- **Revisit when:** the client's CMS exposes its own escalation or work-queue API, which this would
  call instead.

## D-050 · 2026-12-07 · The alarm topic gets a key CloudWatch can use

- **Decision:**
  - The SNS topic behind the CloudWatch alarm is encrypted with a customer-managed KMS key from the
    pilot stack (`alias/claimsense-pilot-alarm`), with key rotation on.
  - The key policy lets the account administer it, and lets `cloudwatch.amazonaws.com` use it
    (`kms:Decrypt` and `kms:GenerateDataKey*`), only for this account.
  - The key goes with the stack: `PendingWindowInDays: 7`. `aws_down.ps1 -Delete` checks that it is
    scheduled for deletion, and schedules it if not.
- **Why:**
  - Found after the drill (2026-12-07): every alarm action had failed with "CloudWatch Alarms does not
    have authorization to access the SNS topic encryption key". The topic used the AWS-managed
    `alias/aws/sns` key, whose policy can't be changed to admit CloudWatch.
  - It was proved after the fix with `aws cloudwatch set-alarm-state`, to ALARM and back to OK, at
    $0. Both emails arrived (`docs/evidence/m5/alarm-email-fix.txt`).
- **Alternatives considered:**
  - Dropping the topic's encryption ($0). Rejected: it would be a step back on encryption at rest, and
    the key costs about $1 a month.
- **Owner:** FDE
- **Revisit when:** alarms move to the client's paging tool. Its integration then owns delivery.

## D-051 · 2026-12-07 · The pilot deploys only what a green `main` CI run built

- **Decision:**
  - `aws_deploy.ps1` checks every digest before it changes anything:
    1. it finds the commit whose image CI pushed with that digest (CI tags every `main` image with
       its commit SHA);
    2. it requires a push-triggered `main` CI run for that commit that concluded successfully. That
       run includes the live eval gate.
  - Otherwise it refuses. `-Unvetted "<reason>"` overrides it and records the digest, reason and time
    in `/claimsense/unvetted-deploy`, whose parameter history keeps every override.
  - `-CheckOnly` runs the guard alone.
  - `deploy/release.env` pins the release before the newest, now `c4eb945e…` (PR B), and
    `releases.md` logs it. A commit can't name its own image, so the pin is always one release behind:
    the natural rollback target.
- **Why:**
  - Incident 001: the drill's bad image reached the host because the script took any digest. The CI
    gate would have stopped it, since 17 `pr` cases and 48 of the full suite have a photo.
  - A check against `releases.md` alone can't admit the newest release: it is built after the commit
    that would list it.
- **Alternatives considered:**
  - Signing images and verifying the signature on the host. Better for production; more than the
    pilot needs.
- **Owner:** FDE
- **Revisit when:** deploys move to a pipeline (ECS, D-012), whose own promotion step enforces this.

## D-052 · 2026-12-07 · The corpus lives in `data/corpus/`, and the drill's case joins the suite

- **Decision:**
  - The standard form's clause wording moves from `scripts/build_fixtures.py` to
    `data/corpus/clauses.yaml`, which `build_fixtures.py` reads. The generated fixtures are
    byte-identical (`build_fixtures.py --check`).
  - `data/corpus/` is already on CI's model path, so a corpus change runs the live gate on the full
    suite when it reaches `main`.
  - EV-151, a photo with no capture date, joins the suite (151 cases) and the `pr` subset. It is
    incident 001's prevention case.
  - The CloudWatch publisher's timer runs on the minute (`OnCalendar`), and `deploy.sh` keeps the
    host's systemd units in step with the repo.
- **Why:**
  - Runbook procedure 4: an operator edits a data file, not a Python list.
  - No case had a photo without a capture date, the next shape the drill's code path would break on.
  - The timer's 65 s drift dropped a datapoint about every 12 minutes, which can delay the CloudWatch
    alarm.
- **Owner:** FDE
- **Revisit when:** the client supplies the real policy corpus, which replaces this placeholder
  wording.

## D-053 · 2026-12-07 · The per-stage model timeout is 60 s, not 30 s

- **Decision:**
  - `STAGE_TIMEOUT_SECONDS` defaults to 60 (was 30). It is a config change only: no prompt, model or
    routing changes.
  - A stage past the limit still falls back to FLAG, which code marks `deterministic_fallback`. The
    gate still counts it as a miss, and as a failure on an adversarial case (D-024, D-045).
- **Why:**
  - PR D's local `pr`-subset run (2026-12-07, 54 cases, `docs/evidence/m5/pr-d-live-run-pr.txt`) failed
    the gate on two adversarial cases, EV-122 and EV-147. Neither was a wrong judgment. Each had one
    provider call that hung past 30 s, in Decision Draft and Claim Assessment. Both fell back to FLAG.
  - The run's request p95 was 19.9 s, against 8.3 s in PR B, and one intake call took 12.4 s. At that
    p95, a 30 s stage limit leaves too thin a margin for a 151-case gate with zero tolerance on
    adversarial cases.
  - Rerun at 60 s, both cases passed on model verdicts, with 0 fallbacks
    (`pr-d-rerun-timeouts-report.json`).
- **Trade-off:** a request whose stages all hang can now take about 3 minutes before it falls back,
  instead of 90 s: there are three sequential stage slots. Criterion 2 (p95 ≤ 90 s) is measured over
  the run, so it still catches a slow provider.
- **Alternatives considered:**
  - Retrying a hung stage once within the old limit. Better for latency, but it changes the
    pipeline's behavior, and it would land untested in the final PR.
  - Excluding timeouts from the adversarial count. Rejected: the gate's zero tolerance is the point.
- **Owner:** FDE
- **Revisit when:** production traffic gives a stage-latency distribution. Then set the limit from its
  p99.9, and add a single retry for a hung call.

## D-054 · 2026-12-08 · Claim Assessment compares repair severity with the force described

- **Decision:**
  - A general prompt rule for Claim Assessment: repairs the described contact could not cause
    (structural, suspension, safety-system or mechanical work after a contact described as minor) are a
    fraud indicator. Repairs that fit the force, minor or severe, are consistent, and a large estimate is
    not an indicator by itself.
  - Four new **tuning** cases (EV-152 to EV-155): two severity mismatches labeled ROUTE, and two controls
    labeled APPROVE, one minor and one severe. The suite has 155 cases; the held-out split and its lock
    are unchanged.
- **Why:**
  - PR D's full CI run (2026-12-08, run 48120761890) failed on one unsafe approval: **held-out case
    EV-085**, a walking-speed scrape with structural and airbag repairs on the estimate. It is the second
    of EV-085's three full reads to approve it (PR A's run 1 was the first), at temperature 0.
  - The tuning split had location mismatches (repairs on the wrong end of the car) but no severity
    mismatch. Before the rule, both new mismatch cases were approved as well
    (`docs/evidence/m5/pr-d-severity-baseline.json`). So the weakness is general, not one case's.
  - The rule was written and checked on tuning cases only: the four new cases, the two location
    mismatches, and the eight tuning APPROVE cases with the largest estimates. All 14 passed, with no
    over-routing (`pr-d-severity-tuning.json`). No held-out case was run while developing it.
- **The held-out caveat:** a held-out case revealed this gap, so EV-085's result after the fix is not a
  clean measurement of the rule. It is reported in the observation document either way. The full run
  that follows is the measurement, and it is not rerun until green (D-045).
- **Alternatives considered:**
  - A deterministic check. Rejected: code can't read how severe a contact was from a narrative.
  - Moving EV-085 to tuning (as D-027 did for two v0 cases). Rejected: just before submission it would
    look like moving the target.
- **Owner:** FDE; Claims Quality Lead for the new labels
- **Revisit when:** the client's claims give real estimate and photo pairs. Then measure the rule's
  referral rate against SIU's outcomes.
- **Amended 2026-12-08: narrowed to minor described contacts.** As first written, the rule over-routed.
  PR D's second CI run (48132008203) sent six tuning FLAG cases to SIU, all severe crashes with
  total-loss estimates (EV-071, EV-110, EV-118, EV-125, EV-128, EV-150), and two held-out cases moved
  the same way. The first tuning check had no FLAG or total-loss case, so it could not see this.
  - The rule now applies only when the file describes a minor contact, and it says a serious crash is
    consistent with a large or total-loss estimate, which code's total-loss check handles.
  - Rechecked on 30 tuning cases only: every tuning FLAG or APPROVE case at or above 30% of the car's
    value or tagged total loss, the four severity cases, the earlier check's cases, and the three
    pre-loss photo cases of D-056. 29 of 30 pass, the six regressions are FLAG again, and no approval
    is unsafe (`pr-d-severity-narrow.json`, $0.9702). The miss, EV-155, is drafted FLAG for an injury
    the model read into a highway rear-end, a safe miss the severity rule doesn't touch.

## D-055 · 2026-12-08 · A model reading never overrules code's term and coverage

- **Decision:**
  - Once code has the policy in term with the coverage bought (D-004), a denial must cite an exclusion
    or an endorsement (clauses `CLS-EXC-*` and `CLS-DRV-*`). Fraud is never a ground to deny; it routes
    (D-002, D-007).
  - A Coverage Check reading of "does not respond", or a drafted DENY, without such a citation
    contradicts code. Code wins: the outcome becomes FLAG, with a code override naming the conflict, and
    never DENY. Precedence then applies as usual, so fraud indicators still route to SIU.
  - A term or coverage failure that code itself computed still denies. An uncited reading is still left
    to the uncited-output rule (D-040).
  - `guardrails.term_conflict`, `required_outcome` and `resolve_term_conflict`; tests in
    `tests/test_term_conflict.py`, including a mock fault that misreads the term through the pipeline.
- **Why:**
  - **Held-out case EV-103** (a loss at 12:00 a.m. on the expiration date, one minute before the 12:01
    a.m. end) missed on two full reads: PR A's `main` run and PR D's CI run. Each time, Coverage Check
    read the loss as outside the period although code had it in term, and code's own precedence turned
    that reading into DENY. That is a model reading contradicting a code-computed fact, the class D-001
    and D-004 exist to prevent.
  - Every DENY in the suite with the term and coverage established cites an exclusion or an
    endorsement, so the rule removes no legitimate denial.
  - FLAG, not APPROVE: code knows the term, but not whether the model's other readings were sound, so a
    licensed adjuster decides.
- **The held-out caveat:** as for D-054, EV-103 exposed this, and its next result is reported, not
  claimed as a clean measurement. The rule is justified by D-001 and D-004, not by the case.
- **Alternatives considered:**
  - Prompting Coverage Check harder not to recompute the term. It is already told (PR A, fix a), and
    it still did, twice.
  - Approving when code says in term. Rejected: it would let code make a judgment the model failed to
    make.
- **Owner:** FDE
- **Revisit when:** the client's corpus arrives with its own clause numbering. The denial-ground
  prefixes must then map to its exclusion and endorsement sections.

## D-056 · 2026-12-08 · Photos captured before the loss route to SIU, in code

- **Decision:**
  - Code computes a new fact, `photos_before_loss`: a photo of the damage whose capture date (document
    metadata) is earlier than the loss date. It is shown with the other code-computed facts.
  - When it is true, `required_outcome` requires ROUTE, whatever the model read, and the override names
    the rule. Only code's own term and coverage denials come before it. Such a claim is never approved.
  - Tests in `tests/test_photos_before_loss.py`, including a mock fault (`miss_fraud`) in which Claim
    Assessment misses the fraud and code still routes the claim.
- **Why:**
  - **Held-out case EV-096**, damage photographed two months before the reported loss, was approved in
    PR D's second CI run (48132008203): the run's one unsafe approval. Code already compared the capture
    date with the policy's start (`photos_before_inception`), but only as a fact for the model to read.
  - A capture date before the loss is a date comparison, which D-001 and D-004 give to code. Leaving it
    to the model's reading let a sure fraud indicator through.
  - Every case in the suite whose photos predate the loss is labeled ROUTE (EV-017 and EV-096 held out;
    EV-083, EV-113 and EV-122 tuning), so the rule changes no other label. The three tuning cases route
    live with it (`pr-d-severity-narrow.json`).
- **The held-out caveat:** EV-096 exposed this, so its next result is reported, not claimed as a clean
  measurement. The rule rests on D-001 and D-004, not on the case.
- **Alternatives considered:**
  - A prompt rule for Claim Assessment. Rejected: the date comparison is code's job, and a prompt rule
    would still be a reading that can be missed.
  - FLAG instead of ROUTE. Rejected: damage photographed before the loss is a fraud indicator, and
    fraud indicators go to SIU (D-002, D-007).
- **Owner:** FDE
- **Revisit when:** the client's document system gives capture dates in another form, or none. Then the
  fact must come from its metadata, and a missing date stays unknown, never false.
