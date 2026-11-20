# Matrix Market Local Execution Agent - Remove Scheduled Task
# Run in PowerShell: .\scripts\unschedule-task.ps1

$ErrorActionPreference = "SilentlyContinue"

$TaskName = "MatrixMarketExecutionAgent"
Write-Host "Removing Windows Scheduled Task '$TaskName'..." -ForegroundColor Cyan

schtasks.exe /Delete /TN $TaskName /F 2>$null | Out-Null

Write-Host "Scheduled task removed." -ForegroundColor Green
