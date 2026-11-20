# Matrix Market Local Execution Agent - Configuration Script
# Supports both command-line arguments and interactive prompts:
#   .\scripts\configure.ps1 -BackendUrl "https://your-api.up.railway.app" -PairingToken "xxx"

param(
    [string]$BackendUrl = "",
    [string]$PairingToken = "",
    [string]$DatabaseUrl = "",
    [string]$FernetKey = "",
    [string]$KiteKey = "",
    [string]$KiteSecret = ""
)

$ErrorActionPreference = "Stop"

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Matrix Market Local Execution Agent - Configuration" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

# Locate Python
$VenvPython = Join-Path $AgentDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    # Check parent workspace venv if root workspace venv is used
    $RepoRoot = Split-Path -Parent (Split-Path -Parent $AgentDir)
    $WorkspaceVenv = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $WorkspaceVenv) {
        $VenvPython = $WorkspaceVenv
    } else {
        Write-Host "[ERROR] Virtual environment not found. Please run .\scripts\install.ps1 first." -ForegroundColor Red
        exit 1
    }
}

$ApiDir = Join-Path (Split-Path -Parent $AgentDir) "api"
$env:PYTHONPATH = "$AgentDir;$ApiDir"

# 1. Cloud API URL
$DefaultApi = "http://127.0.0.1:8000"
$ApiInput = $BackendUrl
if ([string]::IsNullOrWhiteSpace($ApiInput)) {
    $ApiInput = Read-Host "Cloud API URL (e.g. https://your-railway-api.up.railway.app or http://127.0.0.1:8000) [default: $DefaultApi]"
    if ([string]::IsNullOrWhiteSpace($ApiInput)) {
        $ApiInput = $DefaultApi
    }
}
& $VenvPython -m agent.main --set-api-url $ApiInput

# 2. Pairing Token
$PairToken = $PairingToken
if ([string]::IsNullOrWhiteSpace($PairToken)) {
    Write-Host ""
    Write-Host "To obtain a pairing token, visit your Web Dashboard -> Execution Nodes -> 'Generate Pairing Token'." -ForegroundColor Yellow
    $PairToken = Read-Host "Pairing Token (leave blank to skip pairing)"
}
if (-not [string]::IsNullOrWhiteSpace($PairToken)) {
    & $VenvPython -m agent.main --pair $PairToken
}

# 3. Railway PostgreSQL Connection String
$UnsecureDbUrl = $DatabaseUrl
if ([string]::IsNullOrWhiteSpace($UnsecureDbUrl)) {
    Write-Host ""
    Write-Host "The Local Execution Agent connects securely via TLS directly to Railway PostgreSQL." -ForegroundColor Yellow
    $DbUrlSec = Read-Host "PostgreSQL DATABASE_URL (postgresql+psycopg://... or postgresql://...)" -AsSecureString
    $BSTR = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($DbUrlSec)
    $UnsecureDbUrl = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($BSTR)
}
if (-not [string]::IsNullOrWhiteSpace($UnsecureDbUrl)) {
    & $VenvPython -m agent.main --set-db $UnsecureDbUrl
    Write-Host "Database connection securely encrypted with Windows DPAPI." -ForegroundColor Green
}

# 4. Encryption Key (Fernet key for decrypting user Kite tokens from DB)
$FKey = $FernetKey
if ([string]::IsNullOrWhiteSpace($FKey)) {
    Write-Host ""
    $FKey = Read-Host "Application Encryption Key (FERNET_KEY / ENCRYPTION_KEY) [leave blank if using environment]"
}
if (-not [string]::IsNullOrWhiteSpace($FKey)) {
    & $VenvPython -c "import sys; from agent.security import load_secure_credentials, save_secure_credentials; from pathlib import Path; p = Path('config'); c = load_secure_credentials(p); c['fernet_key'] = sys.argv[1]; save_secure_credentials(p, c)" "$FKey"
    Write-Host "Encryption key securely stored." -ForegroundColor Green
}

# 5. Kite API Key & Secret (Optional for direct WebSocket feed)
$KKey = $KiteKey
if ([string]::IsNullOrWhiteSpace($KKey)) {
    Write-Host ""
    $KKey = Read-Host "Zerodha Kite API Key (optional for KiteTicker WebSocket) [leave blank if using DB config]"
}
if (-not [string]::IsNullOrWhiteSpace($KKey)) {
    & $VenvPython -m agent.main --set-kite-key $KKey
}

$KSecret = $KiteSecret
if ([string]::IsNullOrWhiteSpace($KSecret)) {
    $KSecretSec = Read-Host "Zerodha Kite API Secret (optional)" -AsSecureString
    $BSTR_Kite = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($KSecretSec)
    $KSecret = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($BSTR_Kite)
}
if (-not [string]::IsNullOrWhiteSpace($KSecret)) {
    & $VenvPython -m agent.main --set-kite-secret $KSecret
}

Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host " Configuration Complete! Running validation..." -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
& $VenvPython -m agent.main --doctor
