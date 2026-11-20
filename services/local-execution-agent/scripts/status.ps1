# Matrix Market Local Execution Agent - Status Check
# Run in PowerShell: .\scripts\status.ps1

$ErrorActionPreference = "Continue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

$PidFile = Join-Path $AgentDir "agent.pid"
$LogFile = Join-Path $AgentDir "logs\agent_service.log"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Matrix Market Local Execution Agent - Live Status" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$IsRunning = $false
$AgentPid = $null

if (Test-Path $PidFile) {
    $AgentPid = Get-Content $PidFile
    if ($AgentPid) {
        $Process = Get-Process -Id $AgentPid -ErrorAction SilentlyContinue
        if ($Process) {
            $IsRunning = $true
            $CpuTime = $Process.TotalProcessorTime.TotalSeconds
            $MemMb = [math]::Round($Process.WorkingSet64 / 1MB, 2)
            Write-Host "Process Status: RUNNING (PID $AgentPid)" -ForegroundColor Green
            Write-Host "Memory Usage:   $MemMb MB" -ForegroundColor White
            Write-Host "CPU Time:       $CpuTime seconds" -ForegroundColor White
        }
    }
}

if (-not $IsRunning) {
    Write-Host "Process Status: STOPPED (Not running)" -ForegroundColor Yellow
}

# Locate Python
$VenvPython = Join-Path $AgentDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $RepoRoot = Split-Path -Parent (Split-Path -Parent $AgentDir)
    $WorkspaceVenv = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $WorkspaceVenv) {
        $VenvPython = $WorkspaceVenv
    }
}

if (Test-Path $VenvPython) {
    $ApiDir = Join-Path (Split-Path -Parent $AgentDir) "api"
    $env:PYTHONPATH = "$AgentDir;$ApiDir"
    & $VenvPython -m agent.main --status
}

if (Test-Path $LogFile) {
    Write-Host "Recent Service Activity (last 10 lines):" -ForegroundColor Cyan
    Get-Content $LogFile -Tail 10
}
Write-Host "==========================================================" -ForegroundColor Cyan
