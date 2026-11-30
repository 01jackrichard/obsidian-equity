# Obsidian Equity Local Execution Agent - Secure Interactive Setup (No CLI Secret Args)
# Run in PowerShell from C:\Work\Webtrade\services\local-execution-agent:
#   .\scripts\configure-secure.ps1

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$AgentDir = Split-Path -Parent $ScriptDir
Set-Location $AgentDir

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Obsidian Equity Agent - Secure DPAPI Configuration" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# Locate Python venv
$VenvPython = Join-Path $AgentDir ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    $RepoRoot = Split-Path -Parent (Split-Path -Parent $AgentDir)
    $WorkspaceVenv = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $WorkspaceVenv) {
        $VenvPython = $WorkspaceVenv
    } else {
        Write-Host "[ERROR] Virtual environment not found. Run .\scripts\install.ps1 first." -ForegroundColor Red
        exit 1
    }
}

# 1. Configure public settings in config\config.json (preserving device_id & device_name)
$ConfigDir = Join-Path $AgentDir "config"
New-Item -ItemType Directory -Force -Path $ConfigDir | Out-Null
$ConfigPath = Join-Path $ConfigDir "config.json"

$cfg = if (Test-Path $ConfigPath) { Get-Content $ConfigPath -Raw | ConvertFrom-Json } else { [pscustomobject]@{} }
$cfg | Add-Member -NotePropertyName "api_origin" -NotePropertyValue "https://web-production-dd552f1c.up.railway.app" -Force
$cfg | Add-Member -NotePropertyName "whitelisted_public_ip" -NotePropertyValue "136.185.14.223" -Force
$cfg | ConvertTo-Json -Depth 5 | Set-Content $ConfigPath -Encoding utf8
Write-Host "[OK] Updated config\config.json (api_origin + whitelisted_public_ip)" -ForegroundColor Green

# 2. Enforce paper-only local flags in .env
$EnvPath = Join-Path $AgentDir ".env"
@"
LIVE_TRADING_ENABLED=false
LIVE_FO_ENABLED=false
EXTERNAL_USER_LIVE_TRADING_ENABLED=false
"@ | Set-Content $EnvPath -Encoding utf8
Write-Host "[OK] Wrote paper-only .env (all live flags false)" -ForegroundColor Green

# 3. Masked input + stdin transfer into local Windows DPAPI (preserves existing agent_token)
Write-Host ""
Write-Host "Enter the two shared production secrets (input is masked, never logged or passed via CLI args):" -ForegroundColor Yellow
$dbSec = Read-Host "PostgreSQL DATABASE_URL (execution_agent)" -AsSecureString
$fkSec = Read-Host "Application ENCRYPTION_KEY (fernet_key)" -AsSecureString

$bstrDb = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($dbSec)
$bstrFk = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($fkSec)
try {
    $dbPlain = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstrDb).Trim()
    $fkPlain = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstrFk).Trim()
    if ([string]::IsNullOrWhiteSpace($dbPlain) -or [string]::IsNullOrWhiteSpace($fkPlain)) {
        throw "Both DATABASE_URL and ENCRYPTION_KEY are required."
    }
    $payload = @{ database_url = $dbPlain; fernet_key = $fkPlain } | ConvertTo-Json -Compress

    $payload | & $VenvPython -c "
import sys, json
sys.path.insert(0, '.')
from pathlib import Path
from cryptography.fernet import Fernet
from agent.security import load_secure_credentials, save_secure_credentials

data = json.loads(sys.stdin.read())
db_url = data['database_url']
fkey = data['fernet_key']

if 'sslmode=require' not in db_url:
    raise ValueError('DATABASE_URL must include sslmode=require')
Fernet(fkey.encode())

p = Path('config')
creds = load_secure_credentials(p)
if not creds.get('agent_token'):
    raise RuntimeError('Existing agent_token not found in config/credentials.enc! Pair device first.')

creds['database_url'] = db_url
creds['fernet_key'] = fkey
save_secure_credentials(p, creds)
print('[OK] DPAPI credentials updated. Keys present:', sorted(creds.keys()))
"
    if ($LASTEXITCODE -ne 0) { throw "Failed to save DPAPI credentials." }
} finally {
    [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstrDb)
    [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstrFk)
    $dbPlain = $null
    $fkPlain = $null
    $payload = $null
}

# 4. Verify dependencies, app.worker, app.brokers.decrypt, PostgreSQL TLS, advisory lock, and grants
$ApiDir = Join-Path (Split-Path -Parent $AgentDir) "api"
$env:PYTHONPATH = "$AgentDir;$ApiDir"

Write-Host ""
Write-Host "Running automated TLS, permission, and encryption verification..." -ForegroundColor Cyan
& $VenvPython -c "
import os
from pathlib import Path
import psycopg
from agent.bootstrap import load_agent_config
from agent.security import load_secure_credentials

# Verify packages
for pkg in ['httpx', 'sqlalchemy', 'psycopg', 'pydantic', 'pydantic_settings', 'cryptography', 'websockets', 'dotenv', 'argon2']:
    __import__(pkg)
print('[PASS] Python dependencies')

cfg = load_agent_config()
assert cfg.is_paired(), 'Device pairing missing!'
assert cfg.has_db_access(), 'Database URL missing!'
assert cfg.fernet_key, 'Fernet key missing!'
print(f'[PASS] Device identity preserved: {cfg.device_name} ({cfg.device_id})')

os.environ['DATABASE_URL'] = cfg.database_url
os.environ['ENCRYPTION_KEY'] = cfg.fernet_key

from app.worker import run_once
from app.brokers import encrypt, decrypt
assert decrypt(encrypt('obsidian-verify')) == 'obsidian-verify'
print('[PASS] app.worker import + app.brokers.decrypt() roundtrip')

pg_url = cfg.database_url.replace('postgresql+psycopg://', 'postgresql://')
with psycopg.connect(pg_url, connect_timeout=10) as conn:
    with conn.cursor() as cur:
        cur.execute('SELECT current_user, (SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()), pg_try_advisory_xact_lock(72193624)')
        user, tls, lock_ok = cur.fetchone()
        assert user == 'execution_agent', f'Unexpected DB user: {user}'
        assert tls is True, 'PostgreSQL TLS is not active!'
        assert lock_ok is True, 'Advisory lock failed!'
        print(f'[PASS] PostgreSQL TLS & advisory lock (user={user}, ssl={tls}, lock={lock_ok})')

        cur.execute('SELECT COUNT(*) FROM trading_sessions')
        cur.fetchone()
        cur.execute('SELECT COUNT(*) FROM records')
        cur.fetchone()
        cur.execute('SELECT COUNT(*) FROM heartbeats')
        cur.fetchone()
        cur.execute('SELECT COUNT(*) FROM commands')
        cur.fetchone()
        cur.execute('SELECT id, disabled, role FROM users LIMIT 1')
        cur.fetchone()
        cur.execute('SELECT user_id, account, expires FROM broker_connections LIMIT 1')
        cur.fetchone()
        print('[PASS] Required least-privilege table & column permissions')
"
if ($LASTEXITCODE -ne 0) { throw "Verification failed." }

# 5. Run doctor.ps1 and status.ps1 (Node-Design remains STOPPED)
Write-Host ""
& (Join-Path $ScriptDir "doctor.ps1")
& (Join-Path $ScriptDir "status.ps1")
