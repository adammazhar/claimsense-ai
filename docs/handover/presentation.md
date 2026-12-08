---
marp: true
theme: claimsense
paginate: true
size: 16:9
title: ClaimSense AI, steering committee handover
footer: ClaimSense AI · handover · 2026-12-08 · all data synthetic
---

<!--
Rendered with a pinned Marp CLI and the deck's theme:
  npx --yes @marp-team/marp-cli@4.5.1 --no-stdin docs/handover/presentation.md --theme-set docs/handover/claimsense-theme.css --pdf -o docs/handover/presentation.pdf
  (The input goes first: --theme-set takes a list and would swallow it.)
-->

<!-- _class: title -->
<!-- _paginate: false -->

# ClaimSense AI

### A first decision on every motor claim, cited, in seconds

Steering committee handover · 2026-12-08

Adam Mazhar, Forward Deployed Engineer

---

## Adjusters spend their time assembling files, not deciding

- One adjuster makes every first decision **by hand, across three systems** that don't talk to each other: claims, policy administration and documents.
- Most of the time goes into **assembling the file**, not deciding.
- The reasoning lives in inboxes, and fraud referral fires on a **score threshold**, not on a reading of the file.

A bigger rule table can't fix this: coverage turns on clause wording, and fraud on whether the story holds across documents.

---

## ClaimSense drafts a cited first decision in seconds; the adjuster decides

1. The adjuster opens a claim. ClaimSense has already gathered the claim, the policy as of the loss date, and the documents.
2. In **about 10 seconds** it drafts one outcome: **approve, deny, flag for the adjuster, or route to the fraud team**.
3. Every judgment points to the clause or document it rests on. Dates and money are calculated by code, and the page shows which is which.
4. **The adjuster confirms or overrides.** Nothing is final, and no money moves, without them.

---

## 96.8% right on 155 test claims, with no unsafe approvals

<div class="callouts">
<div class="callout"><span class="num">96.8%</span><span class="label">right on all 155 test claims (95% needed to release)</span></div>
<div class="callout"><span class="num">90.6%</span><span class="label">right on claims never used for tuning</span></div>
<div class="callout"><span class="num">0</span><span class="label">unsafe approvals, and 0 of 38 attacks got through</span></div>
<div class="callout"><span class="num">3¢</span><span class="label">model cost per claim, against about $138 of adjuster time saved</span></div>
</div>

| Also measured (synthetic data) | Result | Target |
|---|---:|---:|
| Fraud referrals: suspicious claims caught / referrals that were right | **100% / 91.7%** | 90% / 70% |
| Another claimant's details shown | **0** | 0 |
| Response time, 95% of claims within | **13 seconds** | |

<p class="note">The final test run, on the version we hand over, is in the final release notes.</p>

---

## Each adjuster sees only their own claims, and every access is on record

- Each adjuster signs in as **themselves**. ClaimSense reaches your systems only through **one controlled entry point**, which checks the adjuster's permissions before any model runs.
- An adjuster outside the claim's line gets **"forbidden"**, and the model never sees the file.
- **Every request is on record**, allowed or refused: who, what, which claim and why. A changed or deleted record would show.
- **38 attack scenarios** run before every release: **planted instructions, attempts to reach another claim, and pressure to decide automatically**. All must pass.

---

## Every release must pass the test before it can ship

- **The test:** every new version is checked on the live models before release: 155 claims, at least 95% right, **zero** attacks getting through, **zero** unsafe approvals.
- **What passed is exactly what runs.** The pilot **refuses** any version that didn't pass.
- **The dashboard:** error rate, request volume and response time, with **one alarm** that emails the on-call contact when errors pass 5%.

---

## A faulty release was caught and undone in under 5 minutes

<div class="callouts">
<div class="callout"><span class="num">3:47</span><span class="label">minutes from the faulty release to the alarm</span></div>
<div class="callout"><span class="num">4:38</span><span class="label">minutes until rolled back to the last good release</span></div>
<div class="callout"><span class="num">11:36</span><span class="label">minutes to recovery checked with live claims</span></div>
</div>

In a planned drill, we released a faulty version on purpose. It failed every claim with a photo.

**What we fixed afterward:** the pilot now refuses a version that didn't pass the test, the alarm email now arrives, and the failing scenario is part of every test run.

---

## Your team can run it: the pack, the monthly checks and the owners

- **The handover pack:** the charter and terms, the design, 56 recorded decisions, the evidence, an operations runbook with four procedures, and the drill's incident report.
- **Monthly:** the alarm history, response time, test results for every release, accuracy on unseen claims, model spend per claim, who has access, and adjuster overrides.
- **Owners:** Claims IT runs the pilot and its releases. The Claims Quality Lead owns the test claims and the override review. Compliance owns the policy wording.

---

## A fixed fee, plus a capped bonus only for decisions your adjusters confirm

| Term | Amount |
|---|---:|
| Fixed floor (the expected effort at the rate card) | **$191,430** |
| Outcome bonus: per confirmed recommendation, in an 8-week production pilot | **$15** |
| Bonus cap (2,000 confirmations) | $30,000 |
| **Maximum** | **$221,430** |

The bonus is counted from **your** claims system's records and reconciled by your Quality Lead, never by ClaimSense. $15 is about 11% of the value per claim; you keep the rest.

---

## Four decisions we need from you

1. **Approve the 8-week supervised production pilot** on the personal-auto physical-damage desk, with the controls review for production data.
2. **Supply the policy wording and a sample of real claims,** so accuracy is re-measured on your wording before the pilot starts.
3. **Answer two open questions:** must a collision have a police report before payment? Is 75% of the car's value the total-loss threshold?
4. **Name the owners:** an on-call contact for the alarm, and the Quality Lead who measures confirmations.
