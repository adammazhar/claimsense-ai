<#
.SYNOPSIS
  Run a released image on the local compose stack, by digest (D-048). The pilot host has its own:
  deploy\aws\aws_deploy.ps1.

.DESCRIPTION
  Pulls the image and recreates the five ClaimSense services from it (and the ops profile unless
  -NoOps), then waits for every health check. The running and previous images are kept in
  runtime\deployed.env (git-ignored). Prints UTC timestamps for the incident timeline.
  -Rollback deploys the digest pinned in deploy\release.env.

.EXAMPLE
  .\deploy\deploy.ps1 -Digest sha256:<64 hex>
  .\deploy\deploy.ps1 -Rollback
#>
param([string]$Image, [string]$Digest, [switch]$Rollback, [switch]$NoOps)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $root
$pinned = ((Get-Content deploy\release.env | Where-Object { $_ -match '^CLAIMSENSE_IMAGE=' }) -replace '^CLAIMSENSE_IMAGE=', '').Trim()
if ($Rollback) { $Image = $pinned }
elseif ($Digest) { $Image = "ghcr.io/adammazhar/claimsense-ai@$Digest" }
elseif (-not $Image) { $Image = $pinned }
if ($Image -notmatch '^[a-z0-9./_-]+@sha256:[0-9a-f]{64}$') { throw "Deploy by digest only: '$Image'." }

$state = Join-Path $root 'runtime\deployed.env'
$previous = ''
if (Test-Path $state) { $previous = ((Get-Content $state | Where-Object { $_ -match '^CLAIMSENSE_IMAGE=' }) -replace '^CLAIMSENSE_IMAGE=', '').Trim() }
New-Item -ItemType Directory -Force (Split-Path $state) | Out-Null
[IO.File]::WriteAllText($state, "CLAIMSENSE_IMAGE=$Image`nPREVIOUS_IMAGE=$previous`n", (New-Object Text.UTF8Encoding $false))

$stamp = { (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }
$label = if ($Rollback) { 'rollback_start' } else { 'deploy_start' }
Write-Host "$(& $stamp) $label $Image"
$files = @()
if (Test-Path .env) { $files += @('--env-file', '.env') }
$files += @('--env-file', $state, '-f', 'docker-compose.yml', '-f', 'deploy\compose.release.yml')
if (-not $NoOps) { $files += @('--profile', 'ops') }
docker compose @files pull --quiet cms pas documents door copilot
if ($LASTEXITCODE -ne 0) { throw 'docker compose pull failed' }
docker compose @files up -d --no-build --wait --wait-timeout 180
if ($LASTEXITCODE -ne 0) { throw 'docker compose up failed: a service is not healthy' }
$health = Invoke-RestMethod http://localhost:8000/health -TimeoutSec 10
$done = if ($Rollback) { 'rollback_done' } else { 'deploy_done' }
Write-Host "$(& $stamp) $done   /health -> status $($health.status), brain $($health.brain)"
