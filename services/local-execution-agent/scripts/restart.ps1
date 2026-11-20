# Matrix Market Local Execution Agent - Restart Service
# Run in PowerShell: .\scripts\restart.ps1

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Restarting Matrix Market Execution Agent..." -ForegroundColor Cyan

& "$ScriptDir\stop.ps1"
Start-Sleep -Seconds 1
& "$ScriptDir\start.ps1"
