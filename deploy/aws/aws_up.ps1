<#
.SYNOPSIS
  Create the ClaimSense pilot in AWS (D-048): SSM parameters, then the CloudFormation stack.

.DESCRIPTION
  1. Issues a seat-token set for the pilot only, into tmp\pilot\ (git-ignored): the hashed registry and
     pilot-tokens.env with the plaintext tokens. Keep that file; it is the only copy of the tokens.
  2. Writes the parameters the host reads at boot, under /claimsense/: the release digest (-Digest, or
     the one pinned in deploy\release.env), the brain (mock), the daily cap, the config git ref and the seat registry
     (SecureString). With -WithOpenAIKey it also stores OPENAI_API_KEY from .env as a SecureString.
  3. Deploys deploy\aws\claimsense-pilot.yaml as the stack claimsense-pilot and waits for the host to
     bootstrap (about 10 minutes).
  The alarm email is a stack parameter, given here and never written to the repo. AWS sends a
  confirmation email to it: the alarm can't email until you click the link.

.EXAMPLE
  .\deploy\aws\aws_up.ps1 -AlarmEmail you@example.com -Digest sha256:<64 hex>
#>
param(
    [Parameter(Mandatory = $true)][string]$AlarmEmail,
    [string]$Digest,
    [ValidateSet('t3.small', 't3.medium')][string]$InstanceType = 't3.small',
    [string]$GitRef = 'main',
    [int]$DailyCap = 100,
    [int]$TokenDays = 60,
    [switch]$WithOpenAIKey
)
. (Join-Path $PSScriptRoot '_common.ps1')
Assert-Identity
Set-Location $script:RepoRoot

$pilot = Join-Path $script:RepoRoot 'tmp\pilot'
$registry = Join-Path $pilot 'seats.json'
if (-not (Test-Path $registry)) {
    Write-Host "Issuing pilot seat tokens ($TokenDays days) into tmp\pilot\ (git-ignored)"
    & .\.venv\Scripts\python.exe scripts\issue_seat_tokens.py --registry $registry --env (Join-Path $pilot 'pilot-tokens.env') --backups (Join-Path $pilot 'backups') --ttl-days $TokenDays | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'issue_seat_tokens.py failed' }
} else {
    Write-Host 'Reusing the pilot seat registry in tmp\pilot\'
}
$compact = & .\.venv\Scripts\python.exe -c "import json,sys; print(json.dumps(json.load(open(sys.argv[1], encoding='utf-8')), separators=(',', ':')))" $registry

Write-Host 'SSM parameters:'
Set-PilotParameter '/claimsense/seats' $compact -Secure
Set-PilotParameter '/claimsense/release' (Resolve-Image '' $Digest)
Set-PilotParameter '/claimsense/brain' 'mock'
Set-PilotParameter '/claimsense/daily-cap' "$DailyCap"
Set-PilotParameter '/claimsense/git-ref' $GitRef
if ($WithOpenAIKey) {
    $line = Get-Content .env | Where-Object { $_ -match '^OPENAI_API_KEY=' } | Select-Object -First 1
    if (-not $line) { throw 'No OPENAI_API_KEY in .env' }
    Set-PilotParameter '/claimsense/openai-api-key' (($line -replace '^OPENAI_API_KEY=', '').Trim().Trim('"', "'")) -Secure
}

Write-Host "Deploying stack $script:StackName ($InstanceType). The host bootstraps before the stack completes: about 10 minutes."
Invoke-Aws cloudformation deploy --stack-name $script:StackName --template-file deploy\aws\claimsense-pilot.yaml `
    --capabilities CAPABILITY_IAM --no-fail-on-empty-changeset --tags Project=claimsense `
    --parameter-overrides "AlarmEmail=$AlarmEmail" "InstanceType=$InstanceType" "GitRef=$GitRef" | Out-Null

$url = Get-StackOutput 'Url'
$health = Wait-Health $url 300
Write-Host ""
Write-Host "Pilot up at $url  (brain: $($health.brain))"
Write-Host "Seat tokens: tmp\pilot\pilot-tokens.env. Never paste one on screen in the demo."
Write-Host "Confirm the SNS subscription email, or the alarm can't email you."
Write-Host "Grafana: aws ssm start-session --target <instance> --document-name AWS-StartPortForwardingSession --parameters portNumber=3000,localPortNumber=3000"
Write-Host "Reminders: set a monthly budget on the OpenAI key, create an AWS Budgets alert, and stop the instance after grading (aws_down.ps1 -Stop)."
