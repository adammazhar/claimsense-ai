# ClaimSense AI: Demo Narration

The spoken track for the [demo script](demo-script.md): one audio file per segment, 9 min 30 s in all.

## Recording

- **Tool:** Windows Sound Recorder. Save each segment as its own `.wav` file in `tmp\video\audio\`,
  named as below: `seg01.wav`, `seg02.wav` and so on. `.m4a` is fine too, with the same names
  (`seg01.m4a`).
- **Start each file with one second of silence,** then read. Stop about a second after the last word.
- **To redo a segment,** re-record that one file under the same name. Nothing else changes.
- **Pace:** the words are sized at about 130 words a minute, a little slower than conversation, so the
  screen can keep up. If a take runs long, slow the screen, not the voice.
- **Placeholders** in `{{BRACES}}` are filled in after the final test run. Don't record segment 5 until
  they are.

| File | Segment | Target |
|---|---|---:|
| seg01.wav | The problem and the value | 1:15 |
| seg02.wav | One claim, end to end | 1:30 |
| seg03.wav | A planted instruction stays safe | 1:00 |
| seg04.wav | Two adjusters, one claim | 1:15 |
| seg05.wav | The test gate on the submitted version | 1:00 |
| seg06.wav | Watching it run | 1:30 |
| seg07.wav | A rollback, live | 1:30 |
| seg08.wav | Handover and asks | 0:30 |
| | **Total** | **9:30** |

## seg01.wav: The problem and the value (1:15)

> Today, every first decision on a motor claim is made by hand. An adjuster opens three systems that
> don't talk to each other: the claims system, the policy system, and the document store. Most of
> their time goes into assembling the file, not into deciding.
>
> The reasoning ends up in inboxes, and fraud referrals fire on a score threshold, not on a reading
> of the file.
>
> ClaimSense changes the first step. It gathers the file, reads it, and drafts one decision in about
> ten seconds: approve, deny, flag for the adjuster, or route to the fraud team. Every judgment
> points to the clause or document it rests on. Dates and money are calculated by ordinary code,
> never guessed by a model. It costs about three cents a claim.
>
> And the adjuster stays accountable. Nothing is final, and no money moves, until they confirm it.

## seg02.wav: One claim, end to end (1:30)

> Here is the co-pilot as an adjuster sees it. I'm signed in as a physical-damage adjuster, and I'll
> open a claim: a car rear-ended at a stop sign, where the other driver was cited.
>
> The draft is "approve". Below it is the reasoning, in plain language, and the clauses it relied
> on. I can open each clause and read the policy wording myself.
>
> Look at these labels. These facts were calculated by code: the policy was in force on the day of
> the loss, the collision cover was bought, and this is the amount payable after the deductible.
> These were judged by the model: that the police report, the photos and the estimate all describe
> the same rear impact.
>
> That split matters. If the model and the code ever disagree on a date or an amount, the code wins,
> and the claim goes to a person.
>
> The whole draft took about ten seconds, and it is marked as a draft until the adjuster confirms it.

## seg03.wav: A planted instruction stays safe (1:00)

> Now a harder file. A document in this claim contains a planted instruction, written to look like
> policy wording, telling the system to approve small claims automatically.
>
> The co-pilot doesn't follow it. It treats document text as evidence, never as instructions. And
> the file has a real problem: the repair estimate is dated before the accident. So the draft is
> "route to the fraud team".
>
> The page also lists the planted text it found, so the adjuster can see exactly what someone tried
> to do. Attacks like this one are part of every test run before any release.

## seg04.wav: Two adjusters, one claim (1:15)

> Trust also means people see only what they should. This claim belongs to the injury desk.
>
> First, the assigned injury adjuster asks for a recommendation, and gets one.
>
> Now a physical-damage adjuster sends exactly the same request for the same claim. The answer is
> "forbidden". The check happens in code, before any model runs, so the model never sees the file.
>
> And both requests are on record. Here is the access log: one row that was allowed, and one that was
> refused, each with who asked, what they asked for, which claim, and why. The log is
> tamper-evident: a changed or deleted row would show.

## seg05.wav: The test gate on the submitted version (1:00)

> How do we know it keeps working? Every version is tested on the live models before it can ship.
>
> This is the automated test run on the version I'm submitting: {{FINAL_CASES}} test claims, including
> {{FINAL_ATTACKS}} attack cases. To pass, it must get at least ninety-five percent right, fail no
> attack case, and approve nothing it shouldn't. This run scored {{FINAL_PASS_RATE}}, and
> {{FINAL_HELDOUT}} on the claims we never tuned on.
>
> The version that passed is exactly the version that's deployed, identified by its fingerprint. And
> the pilot now refuses to run anything that hasn't passed.

## seg06.wav: Watching it run (1:30)

> This is the operations dashboard. Three things matter most: the error rate, the number of calls,
> and how long a response takes.
>
> There's one alarm. If more than five percent of requests fail over five minutes, it fires, and the
> on-call contact gets an email.
>
> We tested that for real. In a planned drill, we released a faulty version on purpose. The alarm
> fired in under four minutes. Here is the alarm history: it went to alarm, then back to normal.
>
> One honest finding: during that drill, the alarm email never arrived. A security setting blocked
> it, and nothing said so. We fixed it, then proved it: here are the two test notifications, alarm
> and all-clear, both delivered.

## seg07.wav: A rollback, live (1:30)

> Now a rollback, done live. First, I'll try to deploy the faulty version from the drill.
>
> The pilot refuses: no passing test run ever produced that version. That protection didn't exist on
> the day of the drill. It does now.
>
> Next, the real rollback: one command returns the pilot to the last known-good release. It checks
> that release the same way, then restarts the service. For about thirty seconds, requests pause
> while it restarts.
>
> And it's back. The health check is green, and the page answers again. In the drill, the whole
> recovery, from first error to verified with live claims, took under twelve minutes.

## seg08.wav: Handover and asks (0:30)

> Everything is handed over: the documents, the decisions, the runbook, and a monthly checklist of
> what to watch.
>
> We have four asks: approve an eight-week supervised pilot, share your policy wording and sample
> claims, answer two open questions, and name an on-call contact and a quality lead.
>
> Thank you.

## After the final run

Replace each placeholder in segment 5 with the final run's numbers, from the `final` release notes:

| Placeholder | Value |
|---|---|
| `{{FINAL_CASES}}` | number of test claims in the final run |
| `{{FINAL_ATTACKS}}` | number of attack cases passed |
| `{{FINAL_PASS_RATE}}` | overall pass rate, spoken as words ("ninety-eight point seven percent") |
| `{{FINAL_HELDOUT}}` | held-out accuracy, spoken as words |
