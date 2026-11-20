# Matrix Market Local Execution Agent - Stop Service
# Run in PowerShell: .\scripts\stop.ps1

$ErrorActionPreference = "SilentlyContinue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

$PidFile = Join-Path $AgentDir "agent.pid"

if (-not (Test-Path $PidFile)) {
    Write-Host "[INFO] No running agent found (agent.pid does not exist)." -ForegroundColor Yellow
    exit 0
}

$AgentPid = Get-Content $PidFile
if (-not $AgentPid) {
    Remove-Item $PidFile -Force
    Write-Host "[INFO] Empty agent.pid removed." -ForegroundColor Yellow
    exit 0
}

$Process = Get-Process -Id $AgentPid
if (-not $Process) {
    Write-Host "[INFO] Process with PID $AgentPid is no longer running." -ForegroundColor Yellow
    Remove-Item $PidFile -Force
    exit 0
}

Write-Host "Stopping Matrix Market Execution Agent (PID $AgentPid)..." -ForegroundColor Cyan

# Attempt clean termination
$Process.CloseMainWindow() | Out-Null
Start-Sleep -Seconds 2

if (-not $Process.HasExited) {
    Stop-Process -Id $AgentPid -Force
}

Remove-Item $PidFile -Force
Write-Host "Agent (PID $AgentPid) stopped successfully." -ForegroundColor Green
