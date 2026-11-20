# Matrix Market Local Execution Agent - Safe Uninstall Script
# Run in PowerShell: .\scripts\uninstall.ps1

$ErrorActionPreference = "Continue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

Write-Host "==========================================================" -ForegroundColor Red
Write-Host " Matrix Market Local Execution Agent - Uninstall" -ForegroundColor Red
Write-Host "==========================================================" -ForegroundColor Red

# 1. Stop service if running
& "$ScriptDir\stop.ps1"

# 2. Ask user whether to keep credentials
$Confirm = Read-Host "Do you want to permanently remove local configuration and credentials? (y/N)"
if ($Confirm -eq 'y' -or $Confirm -eq 'Y') {
    Remove-Item (Join-Path $AgentDir "config") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item (Join-Path $AgentDir "logs") -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Local configuration, encrypted credentials, and logs deleted." -ForegroundColor Yellow
} else {
    Write-Host "Local configuration and encrypted credentials preserved in config/." -ForegroundColor Green
}

# 3. Clean .venv if dedicated
$VenvDir = Join-Path $AgentDir ".venv"
if (Test-Path $VenvDir) {
    Remove-Item $VenvDir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Local virtual environment (.venv) removed." -ForegroundColor Green
}

Write-Host "==========================================================" -ForegroundColor Green
Write-Host " Agent uninstallation complete." -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
