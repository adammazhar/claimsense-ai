<#
.SYNOPSIS
  Switch the pilot's brain: mock (free, deterministic) or openai (the live models) (D-048).

.DESCRIPTION
  Sets /claimsense/brain and recreates the co-pilot on the host with the new setting (a few seconds of
  downtime). Every response names its brain ("brain": "mock"), and so does /health.
  openai needs /claimsense/openai-api-key; if it is missing, -UploadKey stores OPENAI_API_KEY from .env.

.EXAMPLE
  .\deploy\aws\aws_set_brain.ps1 mock
#>
param([Parameter(Mandatory = $true)][ValidateSet('mock', 'openai')][string]$Brain, [switch]$UploadKey)
. (Join-Path $PSScriptRoot '_common.ps1')
Assert-Identity
if ($Brain -eq 'openai' -and -not (Test-PilotParameter '/claimsense/openai-api-key')) {
    if (-not $UploadKey) { throw '/claimsense/openai-api-key is not set. Rerun with -UploadKey to store OPENAI_API_KEY from .env.' }
    $line = Get-Content (Join-Path $script:RepoRoot '.env') | Where-Object { $_ -match '^OPENAI_API_KEY=' } | Select-Object -First 1
    if (-not $line) { throw 'No OPENAI_API_KEY in .env' }
    Set-PilotParameter '/claimsense/openai-api-key' (($line -replace '^OPENAI_API_KEY=', '').Trim().Trim('"', "'")) -Secure
}
Set-PilotParameter '/claimsense/brain' $Brain
$out = Invoke-OnHost 'bash /opt/claimsense/repo/deploy/aws/host/deploy.sh --no-git' "brain $Brain"
Write-Host $out
$health = Wait-Health (Get-StackOutput 'Url')
Write-Host "$(Get-UtcStamp) brain is now '$($health.brain)'"
if ($health.brain -ne $Brain) { throw "The host reports brain '$($health.brain)', not '$Brain'." }
