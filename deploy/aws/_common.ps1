# Shared by the aws_*.ps1 scripts (D-048). Windows PowerShell 5.1.
# Never prints a secret or the AWS account ID. Values that hold a secret reach the AWS CLI through a
# temporary JSON file (deleted at once), never as a command-line argument.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

$script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$script:AwsProfile = if ($env:CLAIMSENSE_AWS_PROFILE) { $env:CLAIMSENSE_AWS_PROFILE } else { 'claimsense' }
$script:AwsRegion = 'us-east-1'
$script:StackName = 'claimsense-pilot'
$script:ImageRepo = 'ghcr.io/adammazhar/claimsense-ai'
$script:AwsExe = $null
$found = Get-Command aws -ErrorAction SilentlyContinue
if ($found) { $script:AwsExe = $found.Source }
elseif (Test-Path 'C:\Program Files\Amazon\AWSCLIV2\aws.exe') { $script:AwsExe = 'C:\Program Files\Amazon\AWSCLIV2\aws.exe' }
else { throw 'The AWS CLI v2 is not installed.' }

function Invoke-Aws {
    # Runs the AWS CLI with the pilot's profile and region. Throws on a non-zero exit.
    $output = & $script:AwsExe --profile $script:AwsProfile --region $script:AwsRegion @args
    if ($LASTEXITCODE -ne 0) { throw "aws $($args[0]) $($args[1]) failed (exit $LASTEXITCODE)" }
    return $output
}

function Hide-AccountId([string]$Text) { return ($Text -replace '\d{12}', '<account>') }

function Assert-Identity {
    $arn = Invoke-Aws sts get-caller-identity --query Arn --output text
    Write-Host ("AWS identity: " + (Hide-AccountId $arn) + "  region: $script:AwsRegion")
}

function Invoke-AwsWithJson([string[]]$Command, [hashtable]$Request) {
    # For a request that carries a secret: write it to a temp file only this user can read, pass it with
    # --cli-input-json, and delete it.
    $file = Join-Path $env:TEMP ("claimsense-" + [guid]::NewGuid().ToString('N') + '.json')
    try {
        [IO.File]::WriteAllText($file, ($Request | ConvertTo-Json -Compress -Depth 6), (New-Object Text.UTF8Encoding $false))
        $all = $Command + @('--cli-input-json', "file://$file")
        return Invoke-Aws @all
    } finally {
        Remove-Item -LiteralPath $file -Force -ErrorAction SilentlyContinue
    }
}

function Set-PilotParameter([string]$Name, [string]$Value, [switch]$Secure) {
    $type = if ($Secure) { 'SecureString' } else { 'String' }
    $null = Invoke-AwsWithJson @('ssm', 'put-parameter') @{ Name = $Name; Value = $Value; Type = $type; Overwrite = $true }
    $shown = if ($Secure) { '(secure, not shown)' } else { $Value }
    Write-Host "  $Name = $shown"
}

function Get-PilotParameter([string]$Name) {
    return Invoke-Aws ssm get-parameter --name $Name --query Parameter.Value --output text
}

function Invoke-AwsQuiet {
    # The AWS CLI where a failure is an answer, not an error (a missing parameter, a command not yet
    # registered): stderr is dropped and the exit code is left in $LASTEXITCODE. In PowerShell 5.1,
    # 2>$null under ErrorActionPreference Stop turns any stderr line into a terminating error.
    $ErrorActionPreference = 'Continue'
    return (& $script:AwsExe --profile $script:AwsProfile --region $script:AwsRegion @args 2>$null)
}

function Test-PilotParameter([string]$Name) {
    $null = Invoke-AwsQuiet ssm get-parameter --name $Name --query Parameter.Name --output text
    return ($LASTEXITCODE -eq 0)
}

function Get-StackOutput([string]$Key) {
    return Invoke-Aws cloudformation describe-stacks --stack-name $script:StackName --query "Stacks[0].Outputs[?OutputKey=='$Key'].OutputValue" --output text
}

function Get-PinnedRelease {
    $line = Get-Content (Join-Path $script:RepoRoot 'deploy\release.env') | Where-Object { $_ -match '^CLAIMSENSE_IMAGE=' }
    return ($line -replace '^CLAIMSENSE_IMAGE=', '').Trim()
}

function Resolve-Image([string]$Image, [string]$Digest) {
    if ($Digest) { $Image = "$script:ImageRepo@$Digest" }
    if (-not $Image) { $Image = Get-PinnedRelease }
    if ($Image -notmatch '^[a-z0-9./_-]+@sha256:[0-9a-f]{64}$') { throw "Deploy by digest only: '$Image' is not <repo>@sha256:<64 hex>." }
    return $Image
}

function Find-ReleaseCommit([string]$Digest) {
    # The commit whose image CI pushed with this digest. CI tags every main image with its commit SHA,
    # so look for a 40-hex tag that resolves to the digest. Anonymous: the package is public.
    $repo = $script:ImageRepo -replace '^ghcr\.io/', ''
    $token = (Invoke-RestMethod -Uri "https://ghcr.io/token?scope=repository:${repo}:pull").token
    $auth = @{ Authorization = "Bearer $token" }
    $tags = (Invoke-RestMethod -Uri "https://ghcr.io/v2/$repo/tags/list?n=1000" -Headers $auth).tags |
        Where-Object { $_ -match '^[0-9a-f]{40}$' }
    $accept = 'application/vnd.oci.image.index.v1+json,application/vnd.oci.image.manifest.v1+json,application/vnd.docker.distribution.manifest.v2+json'
    foreach ($tag in $tags) {
        $head = Invoke-WebRequest -UseBasicParsing -Method Head -Uri "https://ghcr.io/v2/$repo/manifests/$tag" -Headers ($auth + @{ Accept = $accept })
        if ($head.Headers['Docker-Content-Digest'] -eq $Digest) { return $tag }
    }
    return $null
}

function Assert-VettedRelease([string]$Image, [string]$Unvetted) {
    # The deploy guard (D-051): deploy only an image that a green main CI run built, which means it passed
    # the live eval gate. Anything else needs -Unvetted "<reason>", recorded in SSM, whose history keeps
    # every override. Needs gh (authenticated) for the CI lookup.
    $digest = $Image.Split('@')[1]
    $commit = Find-ReleaseCommit $digest
    $green = 0
    if ($commit) {
        # Parsed here, not with --jq: PowerShell 5.1 strips the inner quotes of a native argument.
        $runs = & gh run list --repo 'adammazhar/claimsense-ai' --workflow ci.yml --branch main --commit $commit `
            --json event,conclusion | ConvertFrom-Json
        $green = @($runs | Where-Object { $_.event -eq 'push' -and $_.conclusion -eq 'success' }).Count
    }
    if ($green -gt 0) {
        Write-Host "  vetted: built by a green main CI run on commit $($commit.Substring(0, 7))"
        return
    }
    $why = if ($commit) { "commit $($commit.Substring(0, 7)) has no green main CI run" } else { 'no main CI build has this digest' }
    if (-not $Unvetted) {
        throw "Refusing to deploy ${digest}: $why. Deploy a release CI built, or pass -Unvetted '<reason>' (recorded)."
    }
    Write-Warning "UNVETTED deploy of ${digest} ($why). Reason: $Unvetted"
    $record = @{ digest = $digest; reason = $Unvetted; at = (Get-UtcStamp); why = $why } | ConvertTo-Json -Compress
    Set-PilotParameter '/claimsense/unvetted-deploy' $record
}

function Invoke-OnHost([string]$Script, [string]$Comment, [int]$TimeoutSeconds = 900) {
    # Run a shell command on the pilot host through SSM Run Command (no SSH), wait, and return its output.
    $instance = Get-StackOutput 'InstanceId'
    $sent = Invoke-AwsWithJson @('ssm', 'send-command', '--query', 'Command.CommandId', '--output', 'text') @{
        InstanceIds = @($instance); DocumentName = 'AWS-RunShellScript'; Comment = $Comment
        TimeoutSeconds = $TimeoutSeconds; Parameters = @{ commands = @($Script); executionTimeout = @("$TimeoutSeconds") }
    }
    $id = "$sent".Trim()
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds + 60)
    do {
        Start-Sleep -Seconds 5
        $status = Invoke-AwsQuiet ssm get-command-invocation --command-id $id --instance-id $instance --query Status --output text
    } while (($status -in @('Pending', 'InProgress', 'Delayed', '')) -and ((Get-Date) -lt $deadline))
    $out = Invoke-Aws ssm get-command-invocation --command-id $id --instance-id $instance --query StandardOutputContent --output text
    $err = Invoke-Aws ssm get-command-invocation --command-id $id --instance-id $instance --query StandardErrorContent --output text
    if ($status -ne 'Success') {
        Write-Host $out
        Write-Host (Hide-AccountId $err)
        throw "On the host: $Comment ended $status."
    }
    return $out
}

function Get-UtcStamp { return (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ') }

function Wait-Health([string]$Url, [int]$Seconds = 180) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        try { return Invoke-RestMethod -Uri "$Url/health" -TimeoutSec 10 } catch { Start-Sleep -Seconds 5 }
    }
    throw "$Url/health did not answer within $Seconds s."
}
