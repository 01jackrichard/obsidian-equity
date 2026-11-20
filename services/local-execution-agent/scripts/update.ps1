# Matrix Market Local Execution Agent - Safe Update Script
# Run in PowerShell: .\scripts\update.ps1

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Matrix Market Local Execution Agent - Updating" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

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
    Write-Host "[ERROR] Virtual environment not found. Run .\scripts\install.ps1 first." -ForegroundColor Red
    exit 1
}

Write-Host "[1/3] Backing up local configuration..." -ForegroundColor Yellow
$ConfigDir = Join-Path $AgentDir "config"
$BackupDir = Join-Path $AgentDir "config_backup"
if (Test-Path $ConfigDir) {
    Copy-Item -Path $ConfigDir -Destination $BackupDir -Recurse -Force
    Write-Host "Backup created at: $BackupDir" -ForegroundColor Green
}

Write-Host "[2/3] Updating Python dependencies..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -r "$AgentDir\requirements.txt" --upgrade --quiet
Write-Host "Dependencies refreshed successfully." -ForegroundColor Green

Write-Host "[3/3] Running post-update diagnostics..." -ForegroundColor Yellow
$ApiDir = Join-Path (Split-Path -Parent $AgentDir) "api"
$env:PYTHONPATH = "$AgentDir;$ApiDir"
& $VenvPython -m agent.main --doctor

Write-Host "==========================================================" -ForegroundColor Green
Write-Host " Agent update complete. Encrypted credentials preserved." -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
