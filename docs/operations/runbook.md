# ClaimSense pilot runbook

For an operator running the ClaimSense pilot alone, for the first time. Every procedure follows the same
shape: **trigger → dashboard → decision → command → verification**. Each was run once on the pilot on
2026-12-07, and the transcripts are in [`docs/evidence/m5/runbook/`](../evidence/m5/runbook/).

Run every command from the repository root in **Windows PowerShell 5.1** unless a step says otherwise.
Never paste a seat token, the OpenAI key or the AWS account ID into a terminal you share, a ticket or a commit.

## 0. Before you start

### What is running

| Item | Where |
|---|---|
| Pilot URL | `https://98-87-22-206.sslip.io`. The page is at `/`, `GET /health` reports the brain, and the API is under `/v1` |
| Host | One EC2 t3.small in us-east-1, from CloudFormation stack `claimsense-pilot`. No SSH: shell access is through SSM only |
| Services on the host | Caddy (80 and 443, the only public ports), co-pilot, MCP door, mock CMS, PAS and documents, and Prometheus, Alertmanager and Grafana (127.0.0.1 only) |
| Image | `ghcr.io/adammazhar/claimsense-ai`, always deployed **by digest**. The last good release is `sha256:c4eb945e9a9980607893625ae02b8b0bcb0f002822ef26fc93ed8bee25aa0384` |
| Settings | SSM Parameter Store, `/claimsense/*`: `release`, `brain`, `daily-cap`, `git-ref`, `seats` (SecureString) and `openai-api-key` (SecureString). The host renders them at each deploy into `/run/claimsense/env`, a tmpfs file only root can read |
| Alarm | `ClaimSenseErrorRateHigh`: 5xx responses plus fallback verdicts, over recommendations, above 5% for 2 min. It is defined twice, in Alertmanager on the host and in CloudWatch with SNS email |

### Tools

| Tool | Check |
|---|---|
| AWS CLI v2, profile `claimsense`, region us-east-1 | `& 'C:\Program Files\Amazon\AWSCLIV2\aws.exe' --profile claimsense sts get-caller-identity --query Arn` should name `user/claimsense-deployer`. The scripts find the CLI even when it is not on `PATH` |
| Session Manager plugin | `C:\Program Files\Amazon\SessionManagerPlugin\bin\session-manager-plugin.exe` exists. It is needed for the dashboards |
| GitHub CLI | `gh auth status` lists the scopes `repo` and `workflow`, plus `write:packages` and `delete:packages` if you manage images |
| Python | `.\.venv\Scripts\python.exe --version` gives 3.12 |

### Where the secrets live (git-ignored; never commit them)

| File or parameter | Contents |
|---|---|
| `tmp\pilot\pilot-tokens.env` | The pilot's plaintext seat tokens, one `SEAT_TOKEN_<USER>=` line per seat. **This is the only copy.** Hand a token to its seat holder out of band. |
| `tmp\pilot\seats.json` | The pilot's seat registry: SHA-256 hashes, roles and expiry, never a token. It is the source of `/claimsense/seats` |
| `tmp\pilot\roster.json` | The pilot roster (user and role) that tokens are issued from |
| `.env` | Local stack only: `OPENAI_API_KEY` and the local seat tokens |
| `/claimsense/openai-api-key` | The OpenAI key, SSM SecureString. It is on the host only while the brain is `openai` |

### Open the dashboards

```powershell
$env:Path += ';C:\Program Files\Amazon\SessionManagerPlugin\bin'
& 'C:\Program Files\Amazon\AWSCLIV2\aws.exe' --profile claimsense --region us-east-1 ssm start-session `
  --target (& 'C:\Program Files\Amazon\AWSCLIV2\aws.exe' --profile claimsense --region us-east-1 cloudformation describe-stacks --stack-name claimsense-pilot --query "Stacks[0].Outputs[?OutputKey=='InstanceId'].OutputValue" --output text) `
  --document-name AWS-StartPortForwardingSession --parameters "portNumber=3000,localPortNumber=13000"
```

Leave that window open, and browse to `http://127.0.0.1:13000/d/claimsense/claimsense-operations`
(anonymous viewer). The **Grafana** dashboard has these panels:
- **Top row:** Error rate (5 min), Call volume, p95 latency, and the Alarm (OK or FIRING).
- **Charts:** Error rate, Call volume by status, Latency, Denials and other outcomes, Refused door calls,
  and Door calls by tool.

For Alertmanager, forward port `9093` the same way. In **CloudWatch**, the alarm is `ClaimSenseErrorRateHigh`
and its metric is `ClaimSense/ErrorRate5m`. Close a forwarding session with Ctrl+C.

### Cost controls

- **The brain:** `.\deploy\aws\aws_set_brain.ps1 mock` makes requests free. `aws_set_brain.ps1 openai` calls
  the live models, at about $0.03 a recommendation, and keeps the key in SSM.
- **The default:** leave the brain on `mock` unless you are recording a demo.
- **Daily cap:** 100 recommendations per seat per UTC day. Requests past it get 429.
- **Instance:** stop it after grading with `.\deploy\aws\aws_down.ps1 -Stop`, and bring it back with
  `-Start`. `-Delete` tears everything down, and it can't be undone.

## 1. Add a user, or revoke one

**Trigger.** A new adjuster joins the pilot, or someone leaves or loses their token. Act on a lost token at
once.

**Dashboard.** None is needed beforehand. Afterward, "Refused door calls" shows refusals from the revoked seat.

**Decision.**
- **New seat:** decide its role, `adjuster_pd`, `adjuster_bi`, `supervisor`, `siu` or `customer_service`.
  Its claims come from the CMS assignments, which ship in the image.
- **Seat on the pilot only:** add it to the pilot roster. A seat with no assigned claims can sign in but reads
  nothing.
- **Seat that needs claims:** add it to `data/synthetic/seats.json` and `assignments.json` in a code PR.
- **A departure, or a token exposed:** revoke it.
- **Adding re-issues every token.** The mock identity provider issues a new token to every seat when it adds
  one, so plan to hand out all the new tokens.

**Command: add.**

```powershell
# 1. Add {"user_id": "adj-099", "role": "adjuster_pd"} to tmp\pilot\roster.json (edit the file).
# 2. Issue tokens. This re-issues every pilot token and backs up the old file to tmp\pilot\backups\.
.\.venv\Scripts\python.exe scripts\issue_seat_tokens.py --roster tmp\pilot\roster.json `
  --registry tmp\pilot\seats.json --env tmp\pilot\pilot-tokens.env --backups tmp\pilot\backups --ttl-days 60
# 3. Publish the registry: SSM, then a re-render on the host. Run this in a new PowerShell window.
. .\deploy\aws\_common.ps1; Assert-Identity
$seats = & .\.venv\Scripts\python.exe -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1])), separators=(',',':')))" tmp\pilot\seats.json
Set-PilotParameter '/claimsense/seats' $seats -Secure
Invoke-OnHost 'bash /opt/claimsense/repo/deploy/aws/host/render-env.sh' 'seat registry'
```

**Command: revoke.** Run
`.\.venv\Scripts\python.exe scripts\issue_seat_tokens.py --revoke adj-099 --registry tmp\pilot\seats.json --env tmp\pilot\pilot-tokens.env --backups tmp\pilot\backups`.
Remove the seat from `tmp\pilot\roster.json`, so that a later issue doesn't bring it back. Then repeat step 3.
Revoking changes no other token. The door re-reads the registry on its next call, and nothing restarts.

**Verification.**
- **The new seat:** a request with its token is recognized. On a claim it isn't assigned, it gets
  `403 forbidden_scope`, and the door's audit row names the seat.
- **Other seats, after an add:** a previous token gets `401` with audit reason `unknown_token`, and the new
  token works.
- **After a revoke:** the seat gets `401` with audit reason `revoked_token`, and the other seats are
  unaffected.
- **How to read the audit log:**
  `Invoke-OnHost "docker exec repo-door-1 grep -h '<correlation id>' /app/runtime/audit.jsonl" 'audit'`.
- **Evidence:** [`seats.txt`](../evidence/m5/runbook/seats.txt), adding and revoking `adj-099`.

## 2. Roll back a bad release

**Trigger.** `ClaimSenseErrorRateHigh` fires (Grafana shows FIRING, or the CloudWatch alarm is in ALARM)
shortly after a deploy. Users reporting errors after a release is the same trigger.

**Dashboard.**
- **Error rate:** sudden, not gradual.
- **Call volume by status:** 500s mean a code fault. 502 or 503 means a service is down; see known issue 1.
- **Door calls by tool:** if `submit_draft_recommendation` stops while reads continue, requests fail
  between the reads and the agents.

**Decision.**
- **Roll back** if errors began within minutes of a deploy. Do it first, and diagnose afterward.
- **Don't roll back** if no deploy happened recently. Look instead for a backend outage in the co-pilot log:
  `Invoke-OnHost 'docker logs --since 10m repo-copilot-1 2>&1 | tail -50' 'logs'`.
- **Find a failing request** to diagnose afterward: its `X-Correlation-Id` leads to its rows in the door's
  audit log.

**Command.** Roll back to the last good digest, which `docs/evidence/m5/README.md` lists per CI run.

```powershell
.\deploy\aws\aws_deploy.ps1 -Digest sha256:c4eb945e9a9980607893625ae02b8b0bcb0f002822ef26fc93ed8bee25aa0384
```

Without `-Digest`, the script deploys the pin in `deploy\release.env`: the release before the newest, which
`deploy\releases.md` lists. Either way, the script first checks that a green `main` CI run built the image,
and refuses otherwise (D-051). Run it with `-CheckOnly` to check a digest without deploying. Override the
check only with `-Unvetted "<reason>"`, which is recorded in `/claimsense/unvetted-deploy`.

**Verification.**
- **The deploy:** the script prints `deploy_done … status ok`.
- **Health:** `GET /health` returns 200.
- **Errors stop:** "Call volume by status" shows 200 and 403 only.
- **Alarms clear:** Alertmanager has no active alert within about 3 to 5 min, and CloudWatch returns to OK
  about 2 min after that. In the drill it took 3 min and then 4.5 min.
- **Smoke test:** for a full check, switch the brain to `openai`, run 10 known cases (about $0.30), and
  switch back to `mock`.
- **Record it:** log the rollback and its UTC times in an incident report, like
  [`incident-report-001.md`](incident-report-001.md).
- **Evidence:** [`rollback.txt`](../evidence/m5/runbook/rollback.txt), a rehearsal under mock traffic in which
  20 of 20 requests returned 200. The drill has a real rollback: 37 s to a healthy host.

## 3. Escalate a flagged claim

**Trigger.** A recommendation comes back `FLAG` or `ROUTE`, or the adjuster disagrees with it and wants a
supervisor or the SIU to look.

**Dashboard.** None. "Door calls by tool" shows `escalate_claim` afterward.

**Decision.**
- **Supervisor:** for a judgment call, such as injury, a high estimate or a coverage doubt.
- **SIU:** for suspected fraud.
- **What an escalation is:** it records the request and the reason. It decides nothing, moves no money and
  calls no model.
- **Who can escalate:**
  - the assigned adjuster, on that adjuster's own claims;
  - a supervisor, on any claim;
  - SIU, on referred claims only.

**Command.** Use the run ID from the recommendation being escalated. The request body has no `requested_by`
field, because the seat comes from the token.

```powershell
$token = (Get-Content tmp\pilot\pilot-tokens.env | Where-Object { $_ -like 'SEAT_TOKEN_ADJ_004=*' }) -replace '^[^=]+=', ''
$body = '{"target": "supervisor", "reason": "Injury claim with a high estimate; review before payment.", "run_id": "<run_id>"}'
Invoke-RestMethod -Method Post -Uri https://98-87-22-206.sslip.io/v1/claims/CLM-2026-0011/escalation `
  -Headers @{ Authorization = "Bearer $token"; 'X-Correlation-Id' = 'esc-0011' } -ContentType 'application/json' -Body $body
Remove-Variable token
```

**Verification.**
- **Created:** `201` with `status: open`, and `requested_by` is the seat that called.
- **Retried:** sending the same request again returns `200` with `idempotent_replay: true`, not a second
  escalation. The same run and target with a different reason gets `409`.
- **The audit log:** it has an `escalate_claim` row with `allow` and the seat.
- **The CMS:** it lists the escalation:
  `Invoke-OnHost "docker exec repo-cms-1 python -c \"import urllib.request as u; print(u.urlopen('http://localhost:8001/claims/CLM-2026-0011/escalations').read().decode())\"" 'esc'`.
- **Evidence:** [`escalation.txt`](../evidence/m5/runbook/escalation.txt), CLM-2026-0011 to supervisor as
  `adj-004`: 201, then a 200 replay, and `adj-001` refused with 403.

## 4. Update the policy corpus

**Trigger.** A new policy form edition, a corrected clause, or a clause the eval suite shows is missing.

**Dashboard.** None before the change. After the deploy, watch "Error rate" and "Denials and other outcomes"
for a shift in outcomes.

**Decision.**
- **Every clause change goes through a PR,** because it changes what the models cite.
- **Wording or a new clause:** needs eval cases that cite it.
- **A changed threshold or rule:** the deterministic facts in code (D-004) and their cases change too.

**Command.**
1. Edit `data\corpus\clauses.yaml`. That file is the corpus (D-052); `data\synthetic\clauses.json` is
   generated from it. Each clause has an ID, a section, a heading, tags and its text.
2. Run `.\.venv\Scripts\python.exe scripts\build_fixtures.py`. On Windows, if `git diff` is empty but files
   show as modified, the difference is line endings only.
3. Add or adjust eval cases that cite the clause, then run `.\.venv\Scripts\python.exe scripts\check_eval_cases.py`
   and `.\.venv\Scripts\python.exe -m pytest`.
4. Open a PR. A change under `data/corpus/` is on CI's model path, so the live gate runs; add the `full-eval`
   label to run all 155 cases (about $4.70). Merge only when the gate passes.
5. On `main`, CI pushes a new image. Take its digest from the run log (`pushed manifest: sha256:…`).
6. Deploy with `.\deploy\aws\aws_deploy.ps1 -Digest <new digest>`, and record the digest in
   `docs/evidence/m5/README.md`.

**Verification.**
- **Health:** `/health` returns 200.
- **The new text is served:** `GET /v1/claims/<claim>/clauses/<clause_id>` returns the new wording, with a seat
  allowed on that claim.
- **Alarm:** no alarm within 10 min of mock traffic.
- **Evidence:** [`corpus.txt`](../evidence/m5/runbook/corpus.txt), a $0 rehearsal with no content change:
  - the fixtures rebuild identically;
  - the checks pass;
  - all 11 clauses on form SYN-PA-01 are served exactly as in the repo.

  Steps 4 to 6 weren't run here, because they need a real change. PR D, which moved the corpus into
  `data\corpus\clauses.yaml`, ran them: the full gate on the PR, and the deploy by digest afterward.

## Known issues

1. **About 30 s of 502 and 503 on every deploy that changes the image.** Compose recreates every service
   that shares the image, the backends included. Deploy outside working hours, or warn users. A redeploy of
   the same digest recreates nothing.
2. **A backend outage takes about 35 s to fail a request.** The door retries a read 3 times, and the
   co-pilot retries a retryable door error up to 3 times. In the CMS-outage test, that delayed the alarm:
   2 min 21 s to cross 5%, and FIRING after 4 min 26 s. Expect slow 503s and a slower alarm than for a code
   fault.
3. **Escalations live in the mock CMS's memory.** A deploy that changes the image drops them, though the
   door's audit log keeps the record. The production CMS stores them.

Fixed in PR D (2026-12-07), kept here for anyone reading older evidence:

- **CloudWatch alarm emails weren't sent.** The SNS topic used `alias/aws/sns`, which CloudWatch can't use.
  It now has its own key (D-050); the evidence is [`alarm-email-fix.txt`](../evidence/m5/alarm-email-fix.txt).
- **CloudWatch publisher drift.** The timer ran 60 s after the last run ended and dropped a datapoint about
  every 12 minutes. It now runs on the minute, and each deploy installs the repo's units.
- **The old pin.** `deploy\release.env` pinned `22dc5603…`, from before PR B. It now pins `c4eb945e…`.
- **`Invoke-OnHost` under PowerShell 5.1** threw on an AWS CLI stderr line while it polled. It now polls
  quietly.
