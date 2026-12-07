# Incident 001: a bad release fails photo claims (drill, 2026-12-07)

**INCIDENT.** A planned drill on the EC2 pilot (mock brain). Image `drill-bad-001` (`sha256:5d3d0c31…`),
built from an unmerged branch that never ran CI, replaced the good release `sha256:c4eb945e…`. Every
recommendation for a claim with a photo document returned HTTP 500.

**DETECTION.** `ClaimSenseErrorRateHigh` (5xx plus fallback verdicts over recommendations, above 5% for
2 min) fired in Alertmanager, then CloudWatch (its SNS email failed; see the runbook). Trace: failing request `drill-00331`; its door
rows show the reads allowed and no draft, and the co-pilot log names `pipeline.py:239 _claim_file: TypeError`.

**TIMELINE** (UTC). Records: [`drill-timeline.jsonl`](../evidence/m5/drill-timeline.jsonl), [`m5/drill/`](../evidence/m5/drill/).

| Time | Event | Time | Event |
|---|---|---|---|
| 18:50:00 | Mock traffic, 30/min, 8 seats | 19:01:21 | CloudWatch ALARM (email failed) |
| **18:57:12** | **Bad release serving** | **19:01:50** | **Rollback done** (37 s) |
| 18:58:59 | Rule pending (ratio > 5%) | 19:04:48 | Alertmanager resolved |
| **19:00:59** | **First alarm** (Alertmanager) | 19:06:21 | CloudWatch OK |
| 19:01:13 | Triage done, rollback starts | **19:08:48** | **Verified recovery** |

**IMPACT.** 19 of 494 drill requests got a 500 (17 claims, 5 seats; peak error ratio 13.5%); each deploy added
about 30 s of 502/503. No wrong verdict, no out-of-scope data (every such request reaching the door got
403), and $0 of model spend.

**ROOT CAUSE.** A Document Intake change added `receipt_lag_days = received_at - captured_on`: a date subtracted from a
datetime, which raises `TypeError` on every photo. It raised in `_claim_file`, outside the stage-failure
handler, so no fallback ran. Contributing: the image skipped CI, which would have caught it (17 `pr` and
48 full-suite cases have a photo), and the deploy script accepted any digest.

**WHAT HELD.** Both alarms, the audit trail, the door's scope gate, and a one-command rollback by digest.

**TIME TO VERIFIED RECOVERY: 11 min 36 s** from the bad release serving to `/health` ok, the live smoke
subset 10/10 ($0.3086) and both alarms resolved. Detection 3 min 47 s; mitigation 4 min 38 s.

**PREVENTION** (PR D, with approval). **Control:** `aws_deploy.ps1` refuses a digest not in
`deploy/releases.md` (gated `main` builds only), unless given a logged `-Unvetted "<reason>"`. **Eval case:** a
photo with no capture date, a shape no case covers yet. **Also:** a fixed-minute publisher timer (its 65 s
drift dropped two datapoints) and the deploy 502s in the runbook.
