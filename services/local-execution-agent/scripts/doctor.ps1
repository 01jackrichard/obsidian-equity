# Matrix Market Local Execution Agent - Diagnostic Health Check
# Run in PowerShell: .\scripts\doctor.ps1

$ErrorActionPreference = "Continue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

# Locate Python
$VenvPython = Join-Path $AgentDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $RepoRoot = Split-Path -Parent (Split-Path -Parent $AgentDir)
    $WorkspaceVenv = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $WorkspaceVenv) {
        $VenvPython = $WorkspaceVenv
    }
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] Virtual environment Python not found. Run .\scripts\install.ps1 first." -ForegroundColor Red
    exit 1
}

$ApiDir = Join-Path (Split-Path -Parent $AgentDir) "api"
$env:PYTHONPATH = "$AgentDir;$ApiDir"
& $VenvPython -m agent.main --doctor
