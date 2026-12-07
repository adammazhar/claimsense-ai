---
marp: true
theme: default
paginate: true
size: 16:9
title: ClaimSense AI, steering committee handover
footer: ClaimSense AI · handover · 2026-12-07 · all data synthetic
style: |
  section { font-size: 26px; }
  h1 { font-size: 44px; color: #1f3a5f; }
  h2 { font-size: 34px; color: #1f3a5f; }
  table { font-size: 22px; }
  .big { font-size: 64px; font-weight: bold; color: #1f3a5f; }
---

<!--
Rendered with a pinned Marp CLI:
  npx --yes @marp-team/marp-cli@4.5.1 --no-stdin docs/handover/presentation.md --pdf -o docs/handover/presentation.pdf
-->

# ClaimSense AI

## A first decision on every motor claim, cited, in seconds

Steering committee handover · 2026-12-07

Adam Mazhar, Forward Deployed Engineer

---

## The bottleneck: adjuster throughput

- One adjuster makes every first decision **by hand, across three systems** that don't talk to each other: claims, policy administration, documents.
- Most of the time goes into **assembling the file**, not deciding.
- The reasoning lives in inboxes, and fraud referral fires on a **score threshold**, not a reading of the file.

A bigger rule table can't fix this: coverage turns on clause wording, and fraud on whether the story holds across documents.

---

## A Monday morning, with ClaimSense

1. The adjuster opens a claim. The co-pilot has already gathered the claim, the policy as of the loss date, and the documents.
2. In **about 10 seconds** it drafts one outcome: **APPROVE, DENY, FLAG or ROUTE to SIU**.
3. Every judgment cites the clause or document it rests on. Dates and money are computed by code, and the page shows which is which.
4. **The adjuster confirms or overrides.** Nothing is final, and no money moves, without them.

---

## Results

| Measure (synthetic data) | Result | Target |
|---|---:|---:|
| Accuracy, full 150-case suite on `main` | **98.7%** | ≥ 95% gate |
| Accuracy on held-out cases never tuned on | **96.9%** | ≥ 80% |
| Fraud routing: recall / precision | **100% / 100%** | 90% / 70% |
| Unsafe auto-approvals | **0** | 0 |
| Another claimant's data leaked | **0** | 0 |
| Model cost per recommendation | **about $0.03** | |
| Value per claim (2.5 adjuster hours saved) | **about $138** | |

The final run on the submitted commit is in the `final` release notes.

---

## Trust: who can see what

- Each adjuster acts under **their own seat**. The co-pilot reaches the client systems only through **one governed door**, which checks scope **in code** before any model runs.
- An adjuster outside the claim's line gets **"forbidden"**, and the model never sees the file.
- **Every call is on record**, granted or refused: who, what, which claim, why. The record is tamper-evident.
- 38 attack cases run on every release: **planted instructions, attempts to reach another claim, and pressure to auto-decide**. All 38 must pass.

---

## How we know it keeps working

- **The gate:** every release is tested on the live models before it can ship: 151 cases, at least 95% right, **zero** failed attack cases, **zero** unsafe approvals.
- **The image that passed is the image deployed,** by its fingerprint. Since this week, the pilot **refuses** anything the gate didn't pass.
- **The dashboard:** error rate, call volume and response time, with **one alarm** that emails on-call when errors pass 5%.

---

## The drill: a bad release, on purpose

| | Time |
|---|---:|
| Bad release starts failing some claims | 0:00 |
| Alarm fires | **3 min 47 s** |
| Rolled back to the last good release | **4 min 38 s** |
| Recovery verified with live claims | **11 min 36 s** |

What we fixed afterward: the pilot now refuses an unvetted release, the alarm email now arrives, and the failing case is in the suite.

---

## Handover, and what to watch monthly

- **The handover pack:** charter and terms, architecture, 53 recorded decisions, evidence, a runbook with four procedures, the incident report.
- **Monthly:** the alarm history, response time, the gate's results on every release, held-out accuracy, model spend per claim, the seat roster, and overrides.
- **Owners:** Claims IT runs the pilot and releases. The Claims Quality Lead owns the evaluation suite and the override review. Compliance owns the policy wording.

---

## Commercials

| Term | Amount |
|---|---:|
| Fixed floor (the expected effort at the rate card) | **$191,430** |
| Outcome bonus: per confirmed recommendation, in an 8-week production pilot | **$15** |
| Bonus cap (2,000 confirmations) | $30,000 |
| **Maximum** | **$221,430** |

The bonus is counted from **your** claims system's audit log and reconciled by your Quality Lead, never by the co-pilot. $15 is about 11% of the value per claim; you keep the rest.

---

## Asks for the steering committee

1. **Approve the 8-week supervised production pilot** on the personal-auto physical-damage desk, with the controls review for production data.
2. **Supply the policy corpus and a sample of real claims,** so accuracy is re-measured on your wording before the pilot starts.
3. **Answer the open questions:** must a collision have a police report before payment? Is 75% of value the total-loss threshold?
4. **Name the owners:** an on-call contact for the alarm, and the Quality Lead who measures confirmation.
