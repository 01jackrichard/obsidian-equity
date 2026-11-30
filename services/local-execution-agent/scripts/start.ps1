# Matrix Market Local Execution Agent - Start Service
# Run in PowerShell: .\scripts\start.ps1

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

$PidFile = Join-Path $AgentDir "agent.pid"
New-Item -ItemType Directory -Force -Path (Join-Path $AgentDir "logs") | Out-Null
$StdoutLog = Join-Path $AgentDir "logs\agent_stdout.log"
$StderrLog = Join-Path $AgentDir "logs\agent_stderr.log"

# Check if already running
if (Test-Path $PidFile) {
    $OldPid = Get-Content $PidFile -ErrorAction SilentlyContinue
    if ($OldPid) {
        $Process = Get-Process -Id $OldPid -ErrorAction SilentlyContinue
        if ($Process) {
            Write-Host "[INFO] Agent is already running with PID $OldPid" -ForegroundColor Yellow
            exit 0
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

# Locate Python
$VenvPython = Join-Path $AgentDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $RepoRoot = Split-Path -Parent (Split-Path -Parent $AgentDir)
    $WorkspaceVenv = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $WorkspaceVenv) {
        $VenvPython = $WorkspaceVenv
    } else {
        Write-Host "[ERROR] Virtual environment not found. Please run .\scripts\install.ps1 first." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Starting Matrix Market Local Execution Agent in background..." -ForegroundColor Cyan

# Set environment
$ApiDir = Join-Path (Split-Path -Parent $AgentDir) "api"
$env:PYTHONPATH = "$AgentDir;$ApiDir"

# Start background process with separate stdout and stderr logs
$Process = Start-Process -FilePath $VenvPython -ArgumentList "-m", "agent.main", "--run" -WorkingDirectory $AgentDir -RedirectStandardOutput $StdoutLog -RedirectStandardError $StderrLog -PassThru -WindowStyle Hidden

$Process.Id | Out-File -FilePath $PidFile -Encoding ascii

Start-Sleep -Seconds 2

if ($Process.HasExited) {
    Write-Host "[ERROR] Agent process failed to start. Review logs at $StderrLog" -ForegroundColor Red
    if (Test-Path $StderrLog) { Get-Content $StderrLog -Tail 20 }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    exit 1
}

Write-Host "Agent successfully started with PID $($Process.Id)" -ForegroundColor Green
Write-Host "Stdout log: $StdoutLog" -ForegroundColor White
Write-Host "Stderr log: $StderrLog" -ForegroundColor White
Write-Host "Run .\scripts\status.ps1 to check live status, .\scripts\logs.ps1 for logs, or .\scripts\stop.ps1 to stop." -ForegroundColor White
