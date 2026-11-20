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
schtasks.exe /Delete /TN $TaskName /F 2>$null | Out-Null

$Action = "powershell.exe -ExecutionPolicy Bypass -NoProfile -WindowStyle Hidden -File `"$StartScript`""

# Register scheduled task to run at user logon
$SchCmd = "schtasks.exe /Create /TN `"$TaskName`" /TR `"$Action`" /SC ONLOGON /RL LIMITED /F"
Invoke-Expression $SchCmd

Write-Host ""
Write-Host "Scheduled task '$TaskName' registered successfully!" -ForegroundColor Green
Write-Host "The agent will automatically launch on user logon in the background." -ForegroundColor White
Write-Host "To remove this task, run .\scripts\unschedule-task.ps1." -ForegroundColor White
Write-Host "==========================================================" -ForegroundColor Cyan
