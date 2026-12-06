<#
.SYNOPSIS
  Stop, start or tear down the ClaimSense pilot (D-048).

.DESCRIPTION
  -Stop    stops the instance after grading: no compute charge, the address and data are kept (the
           Elastic IP still costs about $0.005 an hour).
  -Start   starts it again; the stack comes back up by itself.
  -Delete  deletes the stack (instance, address, alarm, topic, role) and every /claimsense/ parameter.
           It can't be undone; the address and its certificate are gone.

.EXAMPLE
  .\deploy\aws\aws_down.ps1 -Stop
#>
param([switch]$Stop, [switch]$Start, [switch]$Delete)
. (Join-Path $PSScriptRoot '_common.ps1')
Assert-Identity
if (@($Stop, $Start, $Delete | Where-Object { $_ }).Count -ne 1) { throw 'Give exactly one of -Stop, -Start or -Delete.' }
$instance = Get-StackOutput 'InstanceId'
if ($Stop) {
    $null = Invoke-Aws ec2 stop-instances --instance-ids $instance
    Invoke-Aws ec2 wait instance-stopped --instance-ids $instance
    Write-Host "$(Get-UtcStamp) stopped $instance. Start it again with -Start."
} elseif ($Start) {
    $null = Invoke-Aws ec2 start-instances --instance-ids $instance
    Invoke-Aws ec2 wait instance-running --instance-ids $instance
    $health = Wait-Health (Get-StackOutput 'Url') 600
    Write-Host "$(Get-UtcStamp) running again: brain $($health.brain)"
} else {
    Write-Host "Deleting stack $script:StackName and the /claimsense/ parameters."
    Invoke-Aws cloudformation delete-stack --stack-name $script:StackName
    Invoke-Aws cloudformation wait stack-delete-complete --stack-name $script:StackName
    $names = Invoke-Aws ssm get-parameters-by-path --path /claimsense --recursive --query 'Parameters[].Name' --output text
    foreach ($name in ("$names" -split '\s+' | Where-Object { $_ })) { $null = Invoke-Aws ssm delete-parameter --name $name; Write-Host "  deleted $name" }
    Write-Host "$(Get-UtcStamp) torn down. tmp\pilot\ still holds the pilot tokens; delete it if no longer needed."
}
