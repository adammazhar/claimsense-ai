# ClaimSense AI

A claims adjudication co-pilot for a motor insurer. Given a claim, it returns a first decision
(APPROVE, DENY, FLAG or ROUTE), the reasoning, and the clauses and documents the reasoning rests on. A
licensed adjuster confirms every outcome. Identity, access control, policy dates and money are computed
in code. Four agents read the file and judge it, and every judgment is cited.

All data in this repository is synthetic.

**Start here:** the [handover pack](docs/handover/README.md) indexes everything a new owner needs.

## Status: handed over (Milestone 5, 2026-12-07)

| | Where it stands | Evidence |
|---|---|---|
| **Pilot** | Live at `https://98-87-22-206.sslip.io` on AWS EC2 (t3.small), HTTPS, SSM-only access, mock brain by default | [pilot checks](docs/evidence/m5/README.md#the-pilot-host) |
| **Evaluation** | 155 cases with three adversarial families. The gate is ≥ 95% with zero adversarial failures and zero unsafe approvals; every live run since PR A's prompt fixes has passed it | [M5 evidence](docs/evidence/m5/README.md) |
| **Access** | One governed MCP door under each adjuster's token: scope in code, every call audited, the two-adjuster test in CI | [M4 evidence](docs/evidence/m4/README.md) |
| **Operations** | A dashboard (error rate, call volume, p95), one alarm in Prometheus and one in CloudWatch with email, a drill with 11 min 36 s to verified recovery, a runbook with four procedures, each run on the pilot | [runbook](docs/operations/runbook.md), [incident report](docs/operations/incident-report-001.md) |
| **Release** | Images are built once by CI, gated, pushed by `main` and deployed by digest. The pilot refuses an image no green `main` run built | [releases](deploy/releases.md), D-051 |

## Run it locally

Requires Docker and Python 3.12 or later.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\issue_seat_tokens.py     # the mock identity provider: tokens go to .env
docker compose up --build                                   # the co-pilot, the MCP door and three mock systems
docker compose --profile ops up --build                     # the same, plus Prometheus, Alertmanager and Grafana
```

The stack runs on the mock brain: no key, no cost. Open `http://localhost:8000/`, paste a seat token from
`.env` (for example `SEAT_TOKEN_ADJ_001`) and a claim ID such as `CLM-2026-0026`. Or call the API:

```powershell
$token = (Get-Content .env | Where-Object { $_ -like 'SEAT_TOKEN_ADJ_001=*' }) -replace '^[^=]+=', ''
Invoke-RestMethod -Method Post -Uri http://localhost:8000/v1/claims/CLM-2026-0026/recommendation `
  -Headers @{ Authorization = "Bearer $token" } -ContentType 'application/json' -Body '{}'
```

Each response says who decided. `verdict_source` is `model` or `deterministic_fallback`, `deterministic`
holds what code computed, `judgment` holds what the model concluded, and `brain` says which brain ran. To
use the real models, put `OPENAI_API_KEY` in `.env` and start the stack with `$env:BRAIN="openai"`.

## Operate the pilot

Everything is in the [runbook](docs/operations/runbook.md): prerequisites, then four procedures (add or
revoke a user, roll back, escalate a flagged claim, update the policy corpus) and the known issues. The
scripts are in `deploy/aws/`:

| Script | What it does |
|---|---|
| `aws_up.ps1 -AlarmEmail <address>` | Creates or updates the CloudFormation stack and the `/claimsense/*` settings |
| `aws_deploy.ps1 [-Digest sha256:…]` | Deploys by digest after the guard checks its `main` CI run. With no digest, it rolls back to the pin in `deploy/release.env` |
| `aws_set_brain.ps1 mock\|openai` | Switches the pilot between the mock brain ($0) and the live models |
| `aws_down.ps1 -Stop\|-Start\|-Delete` | Stops or starts the instance, or deletes the stack, the settings and the alarm key |

## Checks

```powershell
.\.venv\Scripts\python.exe -m pytest                          # every test
.\.venv\Scripts\python.exe scripts\check_eval_cases.py        # recomputes every deterministic value in the suite
.\.venv\Scripts\python.exe scripts\build_fixtures.py --check  # data/synthetic/ matches the cases and the corpus
.\.venv\Scripts\python.exe scripts\generate_schemas.py --check
.\.venv\Scripts\python.exe scripts\pricing.py                 # reproduces every number in pricing.md
.\.venv\Scripts\python.exe scripts\run_evals.py               # the gate on the mock brain ($0)
.\.venv\Scripts\python.exe scripts\run_evals.py --brain openai --subset pr   # 54 cases live, about $1.50
```

CI runs the same checks on every PR, then the live gate inside the image it built. That is the `pr`
subset for a code change, or all 155 cases for a model-path change or the `full-eval` label (D-046).

## Where things are

| Path | Contents |
|---|---|
| `src/claimsense/` | The co-pilot API, the pipeline and agents, the MCP door (`door/`), the mock client systems, the contracts |
| `evals/` | The evaluation suite (`suite.yaml` lists the files and subsets); held-out cases locked in `heldout.lock` |
| `data/corpus/` | The policy clause corpus. `data/synthetic/` is generated from it and the eval cases |
| `deploy/` | The release pin and log, the local deploy and rollback scripts, and the AWS pilot (`deploy/aws/`) |
| `ops/` | Prometheus, Alertmanager and Grafana configuration |
| `docs/engagement/` | Charter, SoW, pricing, risks, stakeholders, success criteria, access control |
| `docs/architecture/` | Architecture, contracts, the MCP door |
| `docs/operations/` | The runbook and the incident report |
| `docs/evidence/` | Evidence by milestone: [M3](docs/evidence/m3/README.md), [M4](docs/evidence/m4/README.md), [M5](docs/evidence/m5/README.md) |
| `docs/handover/` | The handover pack |
| [DECISIONS.md](DECISIONS.md) | Every architectural decision, D-001 to D-056 |

## Known limits

- **The data is placeholder.** The claims, policies, documents and clause wording are synthetic, written
  for this engagement. They will be remapped when the client supplies its corpus and fixtures (risk R1).
- **Adjuster confirmation is not measured.** Criterion 3 needs real adjusters reviewing real
  recommendations; the pilot hasn't had them (risk R6).
- **The pilot is one host.** A deploy that changes the image costs about 30 s of 502s, and escalations
  live in the mock CMS's memory. Production moves to the client's platform (D-012, D-048).
