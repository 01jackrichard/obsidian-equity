# Matrix Market Local Execution Agent - Installation Script
# Run in PowerShell: .\scripts\install.ps1

$ErrorActionPreference = "Stop"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Matrix Market Local Execution Agent - Setup & Install" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

Write-Host "[1/5] Checking Python installation..." -ForegroundColor Yellow
$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) {
    $PythonCmd = Get-Command py -ErrorAction SilentlyContinue
}

if (-not $PythonCmd) {
    Write-Host "[ERROR] Python 3.10+ is required but was not found in PATH." -ForegroundColor Red
    Write-Host "Please install Python from https://www.python.org/downloads/ and ensure 'Add to PATH' is checked." -ForegroundColor Red
    exit 1
}

$PyVersion = & $PythonCmd.Source --version
Write-Host "Found: $PyVersion ($($PythonCmd.Source))" -ForegroundColor Green

Write-Host "[2/5] Creating directories..." -ForegroundColor Yellow
New-Item -ItemType Directory -Force -Path "$AgentDir\config" | Out-Null
New-Item -ItemType Directory -Force -Path "$AgentDir\logs" | Out-Null
Write-Host "Directories initialized: config/, logs/" -ForegroundColor Green

Write-Host "[3/5] Setting up Python virtual environment (.venv)..." -ForegroundColor Yellow
$VenvDir = Join-Path $AgentDir ".venv"
if (-not (Test-Path $VenvDir)) {
    & $PythonCmd.Source -m venv $VenvDir
    Write-Host "Virtual environment created at: $VenvDir" -ForegroundColor Green
} else {
    Write-Host "Existing virtual environment detected at: $VenvDir" -ForegroundColor Green
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "[ERROR] Virtual environment Python not found at $VenvPython" -ForegroundColor Red
    exit 1
}

Write-Host "[4/5] Upgrading pip and installing dependencies..." -ForegroundColor Yellow
& $VenvPython -m pip install --upgrade pip --quiet
& $VenvPython -m pip install -r "$AgentDir\requirements.txt" --quiet
Write-Host "Dependencies successfully installed." -ForegroundColor Green

Write-Host "[5/5] Running pre-flight self-diagnostics..." -ForegroundColor Yellow
$env:PYTHONPATH = "$AgentDir"
& $VenvPython -m agent.main --doctor

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host " Installation Complete!" -ForegroundColor Green
Write-Host " Next steps:" -ForegroundColor Cyan
Write-Host " 1. Run .\scripts\configure.ps1 to pair with your dashboard." -ForegroundColor White
Write-Host " 2. Run .\scripts\start.ps1 to begin automated trading execution." -ForegroundColor White
Write-Host "==========================================================" -ForegroundColor Green
