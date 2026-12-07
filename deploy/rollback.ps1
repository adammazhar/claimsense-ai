<#
.SYNOPSIS
  Roll the local stack back to the release pinned in deploy\release.env (D-048).
  On the pilot host: .\deploy\aws\aws_deploy.ps1 with no arguments.
#>
param([switch]$NoOps)
& (Join-Path $PSScriptRoot 'deploy.ps1') -Rollback -NoOps:$NoOps
