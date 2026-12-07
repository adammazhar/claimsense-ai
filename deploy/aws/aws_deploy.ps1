<#
.SYNOPSIS
  Deploy an image to the pilot host by digest, or roll back to the pinned release (D-048).

.DESCRIPTION
  Sets /claimsense/release, then runs deploy/aws/host/deploy.sh on the host through SSM Run Command:
  it renders settings from SSM, takes the compose and ops config from /claimsense/git-ref, pulls the
  image and waits for every service to be healthy. Then it checks /health over HTTPS. Prints UTC
  timestamps for the incident timeline.

  With no -Image or -Digest it deploys the digest pinned in deploy\release.env: that is the rollback.
  -Pin writes the deployed image to deploy\release.env (commit that only for a release that passed CI).

  The guard (D-051): the image must have been built by a green main CI run, so it passed the live eval
  gate. Otherwise the script refuses, unless -Unvetted "<reason>" is given; that override is recorded in
  /claimsense/unvetted-deploy, whose parameter history keeps every one. -CheckOnly runs the guard and stops.

.EXAMPLE
  .\deploy\aws\aws_deploy.ps1 -Digest sha256:<64 hex>     # deploy
  .\deploy\aws\aws_deploy.ps1                             # roll back to the pinned release
  .\deploy\aws\aws_deploy.ps1 -Digest sha256:<64 hex> -CheckOnly
#>
param([string]$Image, [string]$Digest, [string]$GitRef, [switch]$Pin, [string]$Unvetted, [switch]$CheckOnly)
. (Join-Path $PSScriptRoot '_common.ps1')
Assert-Identity
$target = Resolve-Image $Image $Digest
$pinned = Get-PinnedRelease
$kind = if ($target -eq $pinned) { 'pinned release (rollback target)' } else { 'NOT the pinned release' }
Assert-VettedRelease $target $Unvetted
if ($CheckOnly) { return }
$url = Get-StackOutput 'Url'

$started = Get-UtcStamp
Write-Host "$started deploy_start  $($target.Split('@')[1].Substring(0, 19))...  ($kind)"
Set-PilotParameter '/claimsense/release' $target
if ($GitRef) { Set-PilotParameter '/claimsense/git-ref' $GitRef }
$out = Invoke-OnHost 'bash /opt/claimsense/repo/deploy/aws/host/deploy.sh' "deploy $($target.Split('@')[1].Substring(7, 12))"
Write-Host $out
$health = Wait-Health $url
Write-Host "$(Get-UtcStamp) deploy_done   $url/health -> status $($health.status), brain $($health.brain)"

if ($Pin) {
    $file = Join-Path $script:RepoRoot 'deploy\release.env'
    $text = (Get-Content $file) -replace '^CLAIMSENSE_IMAGE=.*$', "CLAIMSENSE_IMAGE=$target"
    [IO.File]::WriteAllText($file, (($text -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
    Write-Host "Pinned in deploy\release.env. Add the row to deploy\releases.md."
}
