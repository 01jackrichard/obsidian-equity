# Matrix Market Local Execution Agent - Windows Task Scheduler Setup
# Run in PowerShell: .\scripts\schedule-task.ps1

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

$TaskName = "MatrixMarketExecutionAgent"
$StartScript = Join-Path $ScriptDir "start.ps1"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Setting up Windows Scheduled Task: $TaskName" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# Unregister previous task if exists
$ErrorActionPreference = "SilentlyContinue"
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false | Out-Null
$ErrorActionPreference = "Stop"

$Action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-ExecutionPolicy Bypass -NoProfile -WindowStyle Hidden -File `"$StartScript`"" `
    -WorkingDirectory $AgentDir
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

# Register manual-only scheduled task (NO AtLogOn / boot trigger, NO auto-restart)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Settings $Settings -Force | Out-Null
Get-ScheduledTask -TaskName $TaskName | Out-Null

Write-Host ""
Write-Host "Scheduled task '$TaskName' registered for MANUAL execution only!" -ForegroundColor Green
Write-Host "Automatic startup at Windows logon/boot is DISABLED." -ForegroundColor White
Write-Host "To start manually: Start-ScheduledTask -TaskName '$TaskName' (or .\scripts\start.ps1)" -ForegroundColor White
Write-Host "To remove this task, run .\scripts\unschedule-task.ps1." -ForegroundColor White
Write-Host "==========================================================" -ForegroundColor Cyan
