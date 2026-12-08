<#
.SYNOPSIS
  Stop, start or tear down the ClaimSense pilot (D-048).

.DESCRIPTION
  -Stop    stops the instance after grading: no compute charge, the address and data are kept (the
           Elastic IP still costs about $0.005 an hour).
  -Start   starts it again; the stack comes back up by itself.
  -Delete  deletes the stack (instance, address, alarm, topic, role) and every /claimsense/ parameter,
           and schedules the alarm topic's KMS key for deletion in 7 days (D-050).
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
    $key = Get-StackOutput 'AlarmKeyId'   # the alarm topic's KMS key (D-050), read before the stack goes
    Invoke-Aws cloudformation delete-stack --stack-name $script:StackName
    Invoke-Aws cloudformation wait stack-delete-complete --stack-name $script:StackName
    if ($key -and $key -ne 'None') {
        # Deleting the stack schedules the key's deletion (PendingWindowInDays 7). Check it, and schedule
        # it here if it isn't: a key that is left behind costs about $1 a month.
        $state = Invoke-Aws kms describe-key --key-id $key --query KeyMetadata.KeyState --output text
        if ($state -ne 'PendingDeletion') {
            $null = Invoke-Aws kms schedule-key-deletion --key-id $key --pending-window-in-days 7
        }
        $when = Invoke-Aws kms describe-key --key-id $key --query KeyMetadata.DeletionDate --output text
        Write-Host "  alarm key $key scheduled for deletion on $when"
    }
    $names = Invoke-Aws ssm get-parameters-by-path --path /claimsense --recursive --query 'Parameters[].Name' --output text
    foreach ($name in ("$names" -split '\s+' | Where-Object { $_ })) { $null = Invoke-Aws ssm delete-parameter --name $name; Write-Host "  deleted $name" }
    Write-Host "$(Get-UtcStamp) torn down. tmp\pilot\ still holds the pilot tokens; delete it if no longer needed."
}
