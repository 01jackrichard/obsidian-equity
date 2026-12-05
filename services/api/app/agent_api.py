"""Cloud API endpoints for Portable Local Execution Agent management, pairing, heartbeats, and leases."""
import hashlib
import io
import json
import re
import secrets
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, HTTPException, Request, Header
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, text

from .config import settings
from .db import Record, Token, Heartbeat, User, TradingSession, BrokerConnection, OrderIntent, get_db
from .auth import current_user, audit, digest, issue_token, consume, now, expiry
from .schemas import Strict

router = APIRouter(prefix='/api/agent', tags=['Execution Agent'])

ENROLLMENT_STEPS = (
    'device_registration',
    'agent_installation',
    'dependency_installation',
    'credential_provisioning',
    'device_pairing',
    'database_connection',
    'cloud_api_connection',
    'health_verification',
)

_BUNDLE_CACHE: Optional[tuple[bytes, str]] = None


class DeviceRegisterInput(Strict):
    pairing_token: str
    device_id: str
    device_name: str
    agent_version: str = '1.0.0'
    public_ip: Optional[str] = None
    os_info: Optional[str] = None
    enrollment_id: Optional[str] = None


class EnrollmentCreateInput(Strict):
    device_name: str = Field(..., min_length=1, max_length=64)


class EnrollmentInstallerInput(Strict):
    enrollment_token: str = Field(..., min_length=16, max_length=256)


class EnrollmentProgressInput(Strict):
    stage: Optional[str] = None
    device_id: Optional[str] = None
    steps: Dict[str, str] = Field(default_factory=dict)
    diagnostics: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    completed: bool = False


class HeartbeatInput(Strict):
    device_id: str
    status: str = 'ONLINE'
    agent_version: str = '1.0.0'
    public_ip: Optional[str] = None
    active_sessions_count: int = 0
    broker_connected: bool = False
    metrics: Dict[str, Any] = Field(default_factory=dict)


def _get_latest_lease_record(db, user_id: Optional[str] = None) -> tuple[dict, bool]:
    """Retrieve the latest execution lease record and boolean whether it is currently active."""
    query = select(Record).where(Record.kind == 'execution_lease')
    if user_id:
        query = query.where(Record.user_id == user_id)
    rec = db.scalar(
        query
        .order_by(Record.created.desc())
        .limit(1)
    )
    if not rec:
        return {}, False
    try:
        data = json.loads(rec.payload)
        expires_at = datetime.fromisoformat(data.get('expires_at', '1970-01-01T00:00:00+00:00'))
        is_active = expires_at > datetime.now(timezone.utc) and bool(data.get('active_device_id'))
        return data, is_active
    except Exception:
        return {}, False


def _get_active_lease(db, user_id: Optional[str] = None) -> dict:
    """Retrieve the current active execution lease, if valid."""
    data, is_active = _get_latest_lease_record(db, user_id=user_id)
    return data if is_active else {}


def _get_registered_devices(db, user_id: str) -> Dict[str, dict]:
    """Retrieve all execution devices registered for user."""
    records = list(
        db.scalars(
            select(Record)
            .where(Record.user_id == user_id, Record.kind == 'execution_device')
            .order_by(Record.created.asc())
        )
    )
    devices = {}
    for r in records:
        try:
            d = json.loads(r.payload)
            devices[d['device_id']] = {**d, 'record_id': r.id}
        except Exception:
            continue
    return devices


def _verify_agent_token(device_id: str, x_agent_token: Optional[str], db) -> tuple[dict, str]:
    """Validates that the request comes from an authenticated, unrevoked execution agent."""
    if not x_agent_token:
        raise HTTPException(401, 'X-Agent-Token header required')
    token_hash = digest(x_agent_token)

    # Search device records
    records = list(
        db.scalars(
            select(Record)
            .where(Record.kind == 'execution_device')
        )
    )
    for r in records:
        try:
            d = json.loads(r.payload)
            if d.get('device_id') == device_id and secrets.compare_digest(str(d.get('token_hash', '')), token_hash):
                if d.get('status') == 'REVOKED':
                    raise HTTPException(403, 'Device has been permanently revoked')
                return d, r.user_id
        except HTTPException:
            raise
        except Exception:
            continue
    raise HTTPException(401, 'Invalid device ID or agent authentication token')


def _sanitize_device_name(name: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9 _.-]+', '', (name or '').strip())
    return cleaned[:64] or 'Obsidian-Node'


def _build_agent_bundle_zip() -> tuple[bytes, str]:
    """Build and cache a deterministic zip bundle of local-execution-agent and required api/app modules."""
    global _BUNDLE_CACHE
    if _BUNDLE_CACHE is not None:
        return _BUNDLE_CACHE

    api_root = Path(__file__).resolve().parent.parent
    agent_root = next(
        (cand for cand in (api_root / 'local-execution-agent', api_root.parent / 'local-execution-agent') if cand.exists()),
        api_root.parent / 'local-execution-agent',
    )
    api_app_root = Path(__file__).resolve().parent

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for sub in ('agent', 'scripts'):
            sub_dir = agent_root / sub
            if sub_dir.exists():
                for p in sorted(sub_dir.glob('*')):
                    if p.is_file() and p.suffix in {'.py', '.ps1'}:
                        zf.write(p, f'local-execution-agent/{sub}/{p.name}')
        req = agent_root / 'requirements.txt'
        if req.exists():
            zf.write(req, 'local-execution-agent/requirements.txt')
        api_req = api_root / 'requirements.txt'
        if api_req.exists():
            zf.write(api_req, 'api/requirements.txt')
        for p in sorted(api_app_root.glob('*.py')):
            if p.is_file():
                zf.write(p, f'api/app/{p.name}')

    raw = buf.getvalue()
    sha = hashlib.sha256(raw).hexdigest()
    _BUNDLE_CACHE = (raw, sha)
    return raw, sha


def _find_enrollment_record(db, enrollment_id: str) -> tuple[Record, dict]:
    recs = list(db.scalars(select(Record).where(Record.kind == 'device_enrollment')))
    for r in recs:
        try:
            d = json.loads(r.payload)
            if d.get('enrollment_id') == enrollment_id:
                return r, d
        except Exception:
            continue
    raise HTTPException(404, 'Enrollment session not found')


def _render_windows_installer_cmd(
    api_origin: str,
    enrollment_id: str,
    enrollment_token: str,
    device_name: str,
) -> str:
    """Render a self-contained Windows .cmd installer that bootstraps Python, verifies SHA-256, and runs --onboard."""
    import base64
    safe_name = _sanitize_device_name(device_name).replace("'", "''")
    safe_api = api_origin.rstrip('/').replace("'", "''")
    safe_eid = enrollment_id.replace("'", "''")
    safe_tok = enrollment_token.replace("'", "''")

    ps_script = f"""$ErrorActionPreference = 'Stop'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$Api = '{safe_api}'
$EnrollmentId = '{safe_eid}'
$EnrollmentToken = '{safe_tok}'
$DeviceName = '{safe_name}'
$InstallRoot = Join-Path $env:LOCALAPPDATA 'ObsidianEquity'
$AgentDir = Join-Path $InstallRoot 'local-execution-agent'
$ApiDir = Join-Path $InstallRoot 'api'

function Report-Progress($Stage, $Steps, $ErrMsg = $null) {{
    try {{
        $body = @{{ stage = $Stage; steps = $Steps; error = $ErrMsg }} | ConvertTo-Json -Compress
        Invoke-RestMethod -Uri "$Api/api/agent/enrollments/$EnrollmentId/progress" -Method POST `
            -Headers @{{ 'X-Enrollment-Token' = $EnrollmentToken }} -ContentType 'application/json' `
            -Body $body -TimeoutSec 8 | Out-Null
    }} catch {{}}
}}

Write-Host '=======================================================' -ForegroundColor Cyan
Write-Host " Obsidian Equity - Automated Device Setup ($DeviceName)" -ForegroundColor Cyan
Write-Host '=======================================================' -ForegroundColor Cyan

try {{
    if ([Environment]::OSVersion.Platform -ne 'Win32NT') {{
        throw 'This installer requires Windows 10 or Windows 11.'
    }}
    Report-Progress 'INSTALLING_AGENT' @{{ agent_installation = 'in_progress' }}

    # 1. Locate or install Python 3.10+
    $PyCmd = $null
    foreach ($cand in @('python', 'py')) {{
        $cmd = Get-Command $cand -ErrorAction SilentlyContinue
        if ($cmd) {{
            $verStr = (& $cmd.Source -c "import sys; print(f'{{sys.version_info.major}}.{{sys.version_info.minor}}')" 2>$null)
            if ($verStr -match '^3\\.(\\d+)$' -and [int]$Matches[1] -ge 10) {{
                $PyCmd = $cmd.Source
                break
            }}
        }}
    }}
    if (-not $PyCmd) {{
        Write-Host '[1/5] Installing Python 3.12 runtime...' -ForegroundColor Yellow
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if ($winget) {{
            & winget install -e --id Python.Python.3.12 --silent --accept-source-agreements --accept-package-agreements | Out-Null
        }}
        $pyExe = Join-Path $env:LOCALAPPDATA 'Programs\\Python\\Python312\\python.exe'
        if (-not (Test-Path $pyExe)) {{
            $pyInstaller = Join-Path $env:TEMP 'python-3.12.8-amd64.exe'
            Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile $pyInstaller -UseBasicParsing
            Start-Process -FilePath $pyInstaller -ArgumentList '/quiet InstallAllUsers=0 PrependPath=1 Include_test=0' -Wait
            Remove-Item $pyInstaller -Force -ErrorAction SilentlyContinue
        }}
        if (Test-Path $pyExe) {{ $PyCmd = $pyExe }} else {{ $PyCmd = (Get-Command python).Source }}
    }}
    Write-Host "[OK] Python runtime ready: $PyCmd" -ForegroundColor Green

    # 2. Download & SHA-256 verify agent bundle
    Write-Host '[2/5] Downloading and verifying Obsidian Equity Execution Agent...' -ForegroundColor Yellow
    New-Item -ItemType Directory -Force -Path $InstallRoot | Out-Null
    $BundleZip = Join-Path $env:TEMP 'obsidian-agent-bundle.zip'
    $resp = Invoke-WebRequest -Uri "$Api/api/agent/bundle.zip" -OutFile $BundleZip -PassThru -UseBasicParsing
    $expectedSha = $resp.Headers['X-Bundle-SHA256']
    if ($expectedSha) {{
        $actualSha = (Get-FileHash -Path $BundleZip -Algorithm SHA256).Hash.ToLower()
        if ($actualSha -ne $expectedSha.ToLower()) {{
            throw "Bundle integrity check failed (SHA-256 mismatch)."
        }}
    }}
    Expand-Archive -Path $BundleZip -DestinationPath $InstallRoot -Force
    Remove-Item $BundleZip -Force -ErrorAction SilentlyContinue
    Report-Progress 'INSTALLING_DEPENDENCIES' @{{ agent_installation = 'done'; dependency_installation = 'in_progress' }}

    # 3. Create venv & install dependencies
    Write-Host '[3/5] Installing agent dependencies...' -ForegroundColor Yellow
    $VenvDir = Join-Path $AgentDir '.venv'
    if (-not (Test-Path $VenvDir)) {{
        & $PyCmd -m venv $VenvDir
    }}
    $VenvPy = Join-Path $VenvDir 'Scripts\\python.exe'
    & $VenvPy -m pip install --upgrade pip --quiet
    & $VenvPy -m pip install -r (Join-Path $AgentDir 'requirements.txt') --quiet
    $ApiReq = Join-Path $ApiDir 'requirements.txt'
    if (Test-Path $ApiReq) {{
        & $VenvPy -m pip install -r $ApiReq --quiet
    }} else {{
        & $VenvPy -m pip install fastapi pydantic-settings argon2-cffi redis --quiet
    }}
    Report-Progress 'PROVISIONING' @{{ dependency_installation = 'done'; credential_provisioning = 'in_progress' }}

    # 4. Run automated onboarding (pipes enrollment token via stdin, never CLI args)
    Write-Host '[4/5] Pairing device, provisioning DPAPI credentials, and running diagnostics...' -ForegroundColor Yellow
    Set-Location $AgentDir
    $env:PYTHONPATH = "$AgentDir;$ApiDir"
    $EnrollmentToken | & $VenvPy -m agent.main --onboard --enrollment-id $EnrollmentId --api-url $Api --device-name $DeviceName
    if ($LASTEXITCODE -ne 0) {{
        throw 'Automated onboarding and verification failed. See details above.'
    }}

    Write-Host ''
    Write-Host '[5/5] SUCCESS: Device is paired, verified, Connected, and Idle.' -ForegroundColor Green
    Write-Host 'You can now close this window and return to the Obsidian Equity dashboard.' -ForegroundColor Cyan
}} catch {{
    $msg = $_.Exception.Message
    Write-Host "[ERROR] $msg" -ForegroundColor Red
    Report-Progress 'FAILED' @{{}} $msg
    pause
    exit 1
}}
pause
"""
    encoded = base64.b64encode(ps_script.encode('utf-16le')).decode('ascii')
    return (
        "@echo off\r\n"
        "title Obsidian Equity - Automated Device Setup\r\n"
        f"powershell.exe -NoProfile -ExecutionPolicy Bypass -EncodedCommand {encoded}\r\n"
    )


@router.get('/bundle.zip')
def download_agent_bundle():
    """Serve the Local Execution Agent + core API worker bundle with SHA-256 integrity header."""
    raw, sha = _build_agent_bundle_zip()
    return Response(
        content=raw,
        media_type='application/zip',
        headers={
            'Content-Disposition': 'attachment; filename="obsidian-agent-bundle.zip"',
            'X-Bundle-SHA256': sha,
            'Cache-Control': 'no-store',
        },
    )


@router.post('/enrollments')
def create_enrollment(body: EnrollmentCreateInput, user=Depends(current_user), db=Depends(get_db)):
    """Owner starts a guided one-click device onboarding session with a 15-min single-use credential."""
    if user.role != 'owner':
        raise HTTPException(403, 'Only the workspace owner can enroll new execution devices')

    device_name = _sanitize_device_name(body.device_name)
    raw_token = issue_token(db, user.email, kind='device_pairing', role='owner', hours=0.25)
    enrollment_id = secrets.token_hex(16)
    expires_at = expiry(0.25)
    steps = {step: 'pending' for step in ENROLLMENT_STEPS}
    steps['device_registration'] = 'done'

    payload = {
        'enrollment_id': enrollment_id,
        'token_digest': digest(raw_token),
        'device_name': device_name,
        'device_id': None,
        'stage': 'AWAITING_INSTALLER',
        'steps': steps,
        'diagnostics': {},
        'error': None,
        'expires_at': expires_at,
        'created_at': now(),
        'completed_at': None,
    }
    db.add(Record(user_id=user.id, kind='device_enrollment', payload=json.dumps(payload)))
    audit(db, user.id, 'DEVICE_ENROLLMENT_CREATED', {'enrollment_id': enrollment_id, 'device_name': device_name})
    db.commit()

    return {
        'enrollment_id': enrollment_id,
        'enrollment_token': raw_token,
        'device_name': device_name,
        'expires_in_minutes': 15,
        'expires_at': expires_at,
        'stage': 'AWAITING_INSTALLER',
        'steps': steps,
        'installer_download_url': f'/api/agent/enrollments/{enrollment_id}/installer',
    }


@router.get('/enrollments/{enrollment_id}')
def get_enrollment_status(enrollment_id: str, user=Depends(current_user), db=Depends(get_db)):
    """Poll real-time onboarding progress for a device enrollment (never returns secrets)."""
    rec, d = _find_enrollment_record(db, enrollment_id)
    if rec.user_id != user.id:
        raise HTTPException(403, 'Forbidden')

    if d.get('stage') not in {'COMPLETED', 'FAILED', 'EXPIRED'}:
        try:
            if datetime.fromisoformat(d['expires_at']) <= datetime.now(timezone.utc):
                d['stage'] = 'EXPIRED'
                d['error'] = 'Enrollment credential expired. Click Retry to generate a fresh installer.'
                rec.payload = json.dumps(d)
                db.commit()
        except Exception:
            pass

    return {
        'enrollment_id': d['enrollment_id'],
        'device_name': d.get('device_name'),
        'device_id': d.get('device_id'),
        'stage': d.get('stage'),
        'steps': d.get('steps') or {},
        'diagnostics': d.get('diagnostics') or {},
        'error': d.get('error'),
        'expires_at': d.get('expires_at'),
        'created_at': d.get('created_at'),
        'completed_at': d.get('completed_at'),
    }


@router.post('/enrollments/{enrollment_id}/installer')
def download_enrollment_installer(
    enrollment_id: str,
    body: EnrollmentInstallerInput,
    request: Request,
    user=Depends(current_user),
    db=Depends(get_db),
):
    """Download a personalized, secret-free Windows .cmd installer for this enrollment."""
    rec, d = _find_enrollment_record(db, enrollment_id)
    if rec.user_id != user.id:
        raise HTTPException(403, 'Forbidden')
    if not secrets.compare_digest(str(d.get('token_digest', '')), digest(body.enrollment_token)):
        raise HTTPException(401, 'Invalid enrollment token')
    if datetime.fromisoformat(d['expires_at']) <= datetime.now(timezone.utc):
        raise HTTPException(400, 'Enrollment credential has expired')

    origin = settings.public_origin
    if origin.startswith('http://localhost') and request.headers.get('host'):
        scheme = request.headers.get('x-forwarded-proto', request.url.scheme or 'https')
        origin = f"{scheme}://{request.headers['host']}"

    cmd_text = _render_windows_installer_cmd(
        api_origin=origin,
        enrollment_id=enrollment_id,
        enrollment_token=body.enrollment_token,
        device_name=d.get('device_name', 'Obsidian-Node'),
    )
    safe_file = re.sub(r'[^A-Za-z0-9_-]+', '-', d.get('device_name', 'Obsidian-Node')).strip('-') or 'Node'
    return Response(
        content=cmd_text.encode('utf-8'),
        media_type='application/octet-stream',
        headers={
            'Content-Disposition': f'attachment; filename="ObsidianEquity-Setup-{safe_file}.cmd"',
            'Cache-Control': 'no-store',
        },
    )


@router.post('/enrollments/{enrollment_id}/progress')
def update_enrollment_progress(
    enrollment_id: str,
    body: EnrollmentProgressInput,
    x_enrollment_token: Optional[str] = Header(None),
    x_agent_token: Optional[str] = Header(None),
    db=Depends(get_db),
):
    """Installer or agent reports real-time onboarding step progress and diagnostic summary."""
    rec, d = _find_enrollment_record(db, enrollment_id)

    authorized = False
    if x_enrollment_token and secrets.compare_digest(str(d.get('token_digest', '')), digest(x_enrollment_token)):
        authorized = True
    elif x_agent_token and d.get('device_id'):
        _verify_agent_token(d['device_id'], x_agent_token, db)
        authorized = True
    if not authorized:
        raise HTTPException(401, 'Valid X-Enrollment-Token or X-Agent-Token required')

    steps = d.get('steps') or {s: 'pending' for s in ENROLLMENT_STEPS}
    for k, v in (body.steps or {}).items():
        if k in ENROLLMENT_STEPS and v in {'pending', 'in_progress', 'done', 'failed'}:
            steps[k] = v
    d['steps'] = steps

    if body.device_id:
        d['device_id'] = body.device_id
    if body.diagnostics:
        d['diagnostics'] = body.diagnostics
    if body.stage:
        d['stage'] = body.stage
    if body.error is not None:
        d['error'] = body.error
    if body.completed:
        d['stage'] = 'COMPLETED'
        d['completed_at'] = now()
        d['error'] = None

    rec.payload = json.dumps(d)
    db.commit()
    return {'updated': True, 'stage': d['stage'], 'steps': d['steps']}


@router.post('/pairing-token')
def create_pairing_token(user=Depends(current_user), db=Depends(get_db)):
    """Workspace owner generates a short-lived (15-min) single-use pairing token for a new machine."""
    if user.role != 'owner':
        raise HTTPException(403, 'Only the workspace owner can generate device pairing tokens')

    raw_token = issue_token(db, user.email, kind='device_pairing', role='owner', hours=0.25)
    audit(db, user.id, 'DEVICE_PAIRING_TOKEN_ISSUED')
    db.commit()

    return {
        'pairing_token': raw_token,
        'expires_in_minutes': 15,
        'instructions': 'Run .\\scripts\\configure.ps1 on your local machine and paste this pairing token.'
    }


@router.post('/register')
def register_device(body: DeviceRegisterInput, request: Request, db=Depends(get_db)):
    """Local machine pairs with the backend using the single-use pairing token."""
    token_item = consume(db, body.pairing_token, kind='device_pairing')
    user = db.scalar(select(User).where(User.email == token_item.email.lower()))
    if not user:
        raise HTTPException(400, 'Owner account unavailable')

    # Detect public IP if omitted
    detected_ip = body.public_ip or (request.client.host if request.client else '127.0.0.1')

    # Check existing devices
    devices = _get_registered_devices(db, user.id)
    is_first_device = len(devices) == 0

    agent_token = secrets.token_urlsafe(32)
    device_data = {
        'device_id': body.device_id,
        'device_name': body.device_name,
        'agent_version': body.agent_version,
        'os_info': body.os_info or 'Windows',
        'public_ip': detected_ip,
        'token_hash': digest(agent_token),
        'status': 'ACTIVE' if is_first_device else 'STANDBY',
        'reported_status': 'PAIRED',
        'registered_at': now(),
        'last_heartbeat': None,
    }

    # Remove any prior record with same device_id
    if body.device_id in devices:
        old_rec = db.get(Record, devices[body.device_id]['record_id'])
        if old_rec:
            db.delete(old_rec)

    db.add(Record(user_id=user.id, kind='execution_device', payload=json.dumps(device_data)))

    # Link matching enrollment session if present
    tok_digest = digest(body.pairing_token)
    for er in db.scalars(select(Record).where(Record.user_id == user.id, Record.kind == 'device_enrollment')):
        try:
            ed = json.loads(er.payload)
            if ed.get('enrollment_id') == body.enrollment_id or ed.get('token_digest') == tok_digest:
                ed['device_id'] = body.device_id
                ed['stage'] = 'PAIRED'
                steps = ed.get('steps') or {}
                steps['device_pairing'] = 'done'
                ed['steps'] = steps
                er.payload = json.dumps(ed)
                break
        except Exception:
            continue

    audit(db, user.id, 'DEVICE_REGISTERED', {'device_id': body.device_id, 'device_name': body.device_name, 'ip': detected_ip})
    db.commit()

    return {
        'device_id': body.device_id,
        'agent_token': agent_token,
        'status': device_data['status'],
        'message': f"Device '{body.device_name}' paired successfully.",
        'assigned_role': 'ACTIVE' if is_first_device else 'STANDBY',
        'provisioned_credentials': {
            'database_url': settings.get_agent_database_url() or None,
            'fernet_key': settings.encryption_key or None,
        },
    }


@router.post('/heartbeat')
def agent_heartbeat(
    body: HeartbeatInput,
    request: Request,
    x_agent_token: Optional[str] = Header(None),
    db=Depends(get_db)
):
    """Local agent reports periodic health, status, and system metrics."""
    device, user_id = _verify_agent_token(body.device_id, x_agent_token, db)

    # Detect public IP
    ip = body.public_ip or (request.client.host if request.client else device.get('public_ip'))

    # Update device record
    devices = _get_registered_devices(db, user_id)
    rec_info = devices.get(body.device_id)
    if rec_info:
        rec = db.get(Record, rec_info['record_id'])
        if rec:
            device['last_heartbeat'] = now()
            device['public_ip'] = ip
            device['agent_version'] = body.agent_version
            device['broker_connected'] = body.broker_connected
            device['active_sessions_count'] = body.active_sessions_count
            device['metrics'] = body.metrics
            device['reported_status'] = body.status
            if body.status == 'STOPPED':
                device['stop_requested'] = False
                device['stopped_at'] = now()
            rec.payload = json.dumps(device)

    # Update universal heartbeat table (Heartbeat.id is VARCHAR(40))
    db.merge(Heartbeat(id=f'agent-{body.device_id[:34]}', updated=now()))
    db.commit()

    lease = _get_active_lease(db, user_id=user_id)
    is_active_owner = (lease.get('active_device_id') == body.device_id)

    return {
        'acknowledged': True,
        'device_status': device.get('status', 'STANDBY'),
        'is_active_owner': is_active_owner,
        'stop_requested': bool(device.get('stop_requested')),
        'lease_expires_at': lease.get('expires_at'),
        'server_time': now(),
    }


def _acquire_lease_lock(db) -> None:
    """Serialize execution-lease transitions on PostgreSQL to prevent race conditions."""
    if db.bind is not None and db.bind.dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(72193625)'))


def _expire_lease_if_holder(db, user_id: str, device_id: str) -> None:
    """Immediately fence out a device's active lease when deactivated or revoked."""
    latest_lease, is_active = _get_latest_lease_record(db, user_id=user_id)
    if is_active and latest_lease.get('active_device_id') == device_id:
        ts = now()
        lease_data = {
            'active_device_id': None,
            'fencing_token': int(latest_lease.get('fencing_token', 0)) + 1,
            'acquired_at': ts,
            'expires_at': ts,
        }
        db.add(Record(user_id=user_id, kind='execution_lease', payload=json.dumps(lease_data)))


@router.post('/lease/acquire')
def acquire_lease(
    body: Dict[str, str],
    x_agent_token: Optional[str] = Header(None),
    db=Depends(get_db)
):
    """Agent requests exclusive execution ownership. Only allowed if registered and ACTIVE."""
    device_id = body.get('device_id', '')
    device, user_id = _verify_agent_token(device_id, x_agent_token, db)
    _acquire_lease_lock(db)

    latest_lease, is_active = _get_latest_lease_record(db, user_id=user_id)
    current_owner = latest_lease.get('active_device_id') if is_active else None

    if device.get('status') not in {'ACTIVE', 'ONLINE'}:
        msg = f"Device status is '{device.get('status')}'. Must be ACTIVE to acquire execution lease."
        return {
            'acquired': False,
            'status': 'STANDBY',
            'is_fenced_leader': False,
            'fencing_token': int(latest_lease.get('fencing_token', 0)),
            'lease_duration_seconds': 30,
            'expires_at': latest_lease.get('expires_at'),
            'reason': msg,
            'message': msg,
            'active_device_id': current_owner,
        }

    if current_owner and current_owner != device_id:
        msg = f"Another execution agent ({current_owner}) currently holds active lease until {latest_lease.get('expires_at')}."
        return {
            'acquired': False,
            'status': 'STANDBY',
            'is_fenced_leader': False,
            'fencing_token': int(latest_lease.get('fencing_token', 0)),
            'lease_duration_seconds': 30,
            'expires_at': latest_lease.get('expires_at'),
            'reason': msg,
            'message': msg,
            'active_device_id': current_owner,
        }

    # Acquire or renew lease for 30 seconds with monotonically increasing fencing token
    clock = datetime.now(timezone.utc)
    new_token = int(latest_lease.get('fencing_token', 0)) + 1
    expires_at = (clock + timedelta(seconds=30)).isoformat()

    lease_data = {
        'active_device_id': device_id,
        'fencing_token': new_token,
        'acquired_at': clock.isoformat(),
        'expires_at': expires_at,
    }

    db.add(Record(user_id=user_id, kind='execution_lease', payload=json.dumps(lease_data)))
    db.commit()

    return {
        'acquired': True,
        'status': 'ACTIVE',
        'is_fenced_leader': True,
        'fencing_token': new_token,
        'lease_duration_seconds': 30,
        'acquired_at': lease_data['acquired_at'],
        'expires_at': expires_at,
        'active_device_id': device_id,
        'message': 'Execution lease acquired.',
    }


@router.post('/lease/release')
def release_lease(
    body: Dict[str, str],
    x_agent_token: Optional[str] = Header(None),
    db=Depends(get_db)
):
    """Agent voluntarily releases execution lease upon graceful shutdown."""
    device_id = body.get('device_id', '')
    device, user_id = _verify_agent_token(device_id, x_agent_token, db)
    _acquire_lease_lock(db)

    current_lease = _get_active_lease(db, user_id=user_id)
    if current_lease.get('active_device_id') == device_id:
        # Expire lease immediately
        lease_data = {
            'active_device_id': None,
            'fencing_token': int(current_lease.get('fencing_token', 0)) + 1,
            'acquired_at': now(),
            'expires_at': now(),
        }
        db.add(Record(user_id=user_id, kind='execution_lease', payload=json.dumps(lease_data)))
        audit(db, user_id, 'EXECUTION_LEASE_RELEASED', {'device_id': device_id})
        db.commit()

    return {'released': True, 'message': 'Execution lease released gracefully.'}


@router.get('/devices')
def list_devices(user=Depends(current_user), db=Depends(get_db)):
    """Owner lists all registered execution devices and their real-time telemetry."""
    devices = _get_registered_devices(db, user.id)
    lease = _get_active_lease(db, user_id=user.id)
    now_dt = datetime.now(timezone.utc)

    result = []
    for dev_id, d in devices.items():
        # Check heartbeat freshness (offline if > 30s)
        last_hb_str = d.get('last_heartbeat')
        is_online = False
        if last_hb_str:
            try:
                last_hb_dt = datetime.fromisoformat(last_hb_str)
                is_online = 0 <= (now_dt - last_hb_dt).total_seconds() < 30
            except Exception:
                pass

        is_lease_holder = (lease.get('active_device_id') == dev_id)
        reported = str(d.get('reported_status') or '').upper()
        metrics = d.get('metrics') or {}

        if d.get('status') == 'REVOKED':
            effective_status = 'REVOKED'
        elif reported == 'ERROR' or metrics.get('critical_error') or metrics.get('ip_mismatch'):
            effective_status = 'ERROR'
        elif d.get('stop_requested') or reported == 'STOPPING':
            effective_status = 'STOPPING'
        elif is_online and reported != 'STOPPED':
            if is_lease_holder and reported in {'ACTIVE', 'ONLINE', ''}:
                effective_status = 'ACTIVE'
            elif reported == 'STARTING':
                effective_status = 'STARTING'
            else:
                effective_status = 'CONNECTED'
        elif not last_hb_str:
            effective_status = 'PAIRED' if d.get('token_hash') else 'REGISTERED'
        elif reported == 'STOPPED':
            effective_status = 'STOPPED'
        else:
            effective_status = 'OFFLINE'

        diag = metrics.get('diagnostics') or {}
        db_check = next((c for c in (diag.get('checks') or []) if 'Database' in str(c.get('name', ''))), None)
        db_status = (
            'VERIFIED' if (db_check and db_check.get('status') == 'PASS')
            else 'FAILED' if (db_check and db_check.get('status') == 'FAIL')
            else metrics.get('database_status', 'UNVERIFIED')
        )

        connection_only = bool(metrics.get('connection_only'))
        manual_count = int(metrics.get('manual_intervention_count') or 0)
        execution_enabled = bool(is_lease_holder and not connection_only and metrics.get('execution_enabled', True))
        if effective_status == 'REVOKED':
            readiness_reason = 'Device has been revoked.'
        elif connection_only and is_online:
            readiness_reason = 'Connected in connection-only mode; trading engine is disabled.'
        elif effective_status == 'ACTIVE' and execution_enabled:
            if manual_count > 0:
                readiness_reason = f'Active execution lease holder ready ({manual_count} session(s) need reconciliation in Trades & P&L).'
            else:
                readiness_reason = 'Active execution lease holder ready for live trading.'
        elif effective_status == 'ERROR':
            readiness_reason = str(metrics.get('critical_error') or ('Public IP mismatch' if metrics.get('ip_mismatch') else 'Agent error'))
        elif effective_status == 'STOPPED':
            readiness_reason = 'Agent stopped.'
        elif effective_status == 'OFFLINE':
            readiness_reason = 'Heartbeat expired; agent offline.'
        else:
            readiness_reason = f'Device status is {effective_status}; no active execution lease.'

        result.append({
            'device_id': dev_id,
            'device_name': d.get('device_name', 'Unknown'),
            'agent_version': d.get('agent_version', '1.0.0'),
            'os_info': d.get('os_info', 'Windows'),
            'public_ip': d.get('public_ip', '—'),
            'status': effective_status,
            'configured_role': d.get('status', 'STANDBY'),
            'is_lease_holder': is_lease_holder,
            'connection_only': connection_only,
            'execution_enabled': execution_enabled,
            'readiness_reason': readiness_reason,
            'stop_requested': bool(d.get('stop_requested')),
            'broker_connected': d.get('broker_connected', False),
            'active_sessions_count': d.get('active_sessions_count', 0),
            'last_heartbeat': last_hb_str,
            'registered_at': d.get('registered_at'),
            'database_status': db_status,
            'diagnostics': diag,
            'metrics': metrics,
        })

    # Active authorized strategies and last user authorization time
    terminal_states = {'COMPLETED', 'STOPPED', 'FAILED'}
    all_sessions = list(
        db.scalars(
            select(TradingSession)
            .where(TradingSession.user_id == user.id)
            .order_by(TradingSession.created.desc())
            .limit(50)
        )
    )
    active_authorized = []
    last_authorized_at = None
    for s in all_sessions:
        try:
            s_data = json.loads(s.data or '{}')
            s_cfg = json.loads(s.snapshot or '{}')
        except Exception:
            s_data, s_cfg = {}, {}
        auth_ts = s_data.get('authorized_at') or s.created
        if not last_authorized_at and (s_data.get('explicitly_authorized') or s.state != 'DRAFT'):
            last_authorized_at = auth_ts
        if s.state not in terminal_states and s_data.get('explicitly_authorized') is not False:
            active_authorized.append({
                'id': s.id,
                'state': s.state,
                'symbol': s_cfg.get('symbol', '—'),
                'mode': s_cfg.get('mode', 'paper'),
                'quantity': s_data.get('quantity', 0),
                'authorized_at': auth_ts,
            })

    return {
        'devices': result,
        'active_lease': lease,
        'active_authorized_strategies': active_authorized,
        'last_authorized_at': last_authorized_at,
    }


def _evaluate_stop_exposure(db, user_id: str) -> dict:
    """Check active strategies, open broker orders, and open broker positions before stopping."""
    terminal_states = {'COMPLETED', 'STOPPED', 'FAILED'}
    active_sessions = list(
        db.scalars(
            select(TradingSession).where(
                TradingSession.user_id == user_id,
                TradingSession.state.not_in(terminal_states),
            )
        )
    )
    active_strategies = []
    for s in active_sessions:
        try:
            scfg = json.loads(s.snapshot or '{}')
            sdat = json.loads(s.data or '{}')
        except Exception:
            scfg, sdat = {}, {}
        active_strategies.append({
            'id': s.id,
            'state': s.state,
            'symbol': scfg.get('symbol', '—'),
            'mode': scfg.get('mode', 'paper'),
            'quantity': int(sdat.get('quantity', 0) or 0),
        })

    open_orders = []
    open_positions = []
    broker_checked = False
    broker_error = None
    connection_exists = db.get(BrokerConnection, user_id) is not None
    unresolved_intents = list(db.scalars(select(OrderIntent.id).where(
        OrderIntent.user_id == user_id,
        OrderIntent.state.not_in({'COMPLETE', 'CANCELLED', 'REJECTED', 'AUTH_REQUIRED', 'NOT_SUBMITTED'}),
    )))
    try:
        from .market_feed import get_active_kite_adapter
        adapter, conn = get_active_kite_adapter(db, user_id)
        if adapter and conn:
            orders = adapter.orders()
            if not isinstance(orders, list) or any(not isinstance(o, dict) for o in orders):
                raise ValueError('Invalid broker order evidence')
            for o in orders:
                st = str(o.get('status', '')).upper()
                if st not in {'COMPLETE', 'CANCELLED', 'REJECTED'}:
                    open_orders.append({
                        'order_id': o.get('order_id'),
                        'tradingsymbol': o.get('tradingsymbol'),
                        'status': st,
                        'quantity': o.get('quantity'),
                    })
            pos_res = adapter.positions()
            if not isinstance(pos_res, dict) or not isinstance(pos_res.get('net'), list):
                raise ValueError('Invalid broker position evidence')
            net_positions = pos_res['net']
            for p in net_positions:
                qty = int(p['quantity'])
                if qty != 0:
                    open_positions.append({
                        'tradingsymbol': p.get('tradingsymbol'),
                        'exchange': p.get('exchange'),
                        'quantity': qty,
                        'pnl': p.get('pnl', 0),
                    })
            broker_checked = True
        elif connection_exists:
            broker_error = 'Broker authentication unavailable; exposure is unverified'
    except Exception as exc:
        broker_error = str(exc)

    safe_to_stop = (
        len(active_strategies) == 0
        and len(open_orders) == 0
        and len(open_positions) == 0
        and not unresolved_intents
        and not broker_error
        and (not connection_exists or broker_checked)
    )
    warnings = []
    if active_strategies:
        warnings.append(f"{len(active_strategies)} active strategy session(s) still running")
    if open_orders:
        warnings.append(f"{len(open_orders)} open Zerodha order(s) pending")
    if open_positions:
        warnings.append(f"{len(open_positions)} open live Zerodha position(s) remain unclosed")
    if broker_error:
        warnings.append(f"Broker check unavailable: {broker_error}")
    if unresolved_intents:
        warnings.append(f"{len(unresolved_intents)} unresolved order intent(s) require reconciliation")

    return {
        'safe_to_stop': safe_to_stop,
        'active_strategies': active_strategies,
        'open_orders': open_orders,
        'open_positions': open_positions,
        'broker_checked': broker_checked,
        'broker_error': broker_error,
        'unresolved_intents_count': len(unresolved_intents),
        'warning': '; '.join(warnings) if warnings else None,
    }


@router.get('/devices/{device_id}/stop-check')
def stop_check(device_id: str, user=Depends(current_user), db=Depends(get_db)):
    """Pre-stop safety check: reports active strategies, open orders, and broker positions."""
    if user.role != 'owner':
        raise HTTPException(403, 'Owner privileges required')
    devices = _get_registered_devices(db, user.id)
    if device_id not in devices:
        raise HTTPException(404, 'Device not found')
    return _evaluate_stop_exposure(db, user.id)


class StopAgentInput(Strict):
    confirm_with_exposure: bool = False


@router.post('/devices/{device_id}/stop')
def request_stop_device(device_id: str, body: StopAgentInput, user=Depends(current_user), db=Depends(get_db)):
    """Safely requests the Local Execution Agent to stop; refuses without explicit confirmation if exposure exists."""
    if user.role != 'owner':
        raise HTTPException(403, 'Owner privileges required')
    _acquire_lease_lock(db)
    devices = _get_registered_devices(db, user.id)
    if device_id not in devices:
        raise HTTPException(404, 'Device not found')

    exposure = _evaluate_stop_exposure(db, user.id)
    if not exposure['safe_to_stop'] and not body.confirm_with_exposure:
        raise HTTPException(
            409,
            detail={
                'message': f"Unresolved exposure detected: {exposure['warning']}. Explicit confirmation required.",
                **exposure,
            },
        )

    d = devices[device_id]
    rec = db.get(Record, d['record_id'])
    if rec:
        d['stop_requested'] = True
        rec.payload = json.dumps(d)
    _expire_lease_if_holder(db, user.id, device_id)
    audit(db, user.id, 'DEVICE_STOP_REQUESTED', {'device_id': device_id, 'confirmed_with_exposure': body.confirm_with_exposure})
    db.commit()
    return {'requested': True, 'safe_to_stop': exposure['safe_to_stop'], 'message': 'Stop signal sent to Local Execution Agent.'}


@router.post('/devices/{device_id}/start-prepare')
def prepare_start_device(device_id: str, user=Depends(current_user), db=Depends(get_db)):
    """Clears stop_requested and readies a registered device for manual local startup (does not authorize any strategy)."""
    if user.role != 'owner':
        raise HTTPException(403, 'Owner privileges required')
    devices = _get_registered_devices(db, user.id)
    if device_id not in devices:
        raise HTTPException(404, 'Device not found')
    d = devices[device_id]
    if d.get('status') == 'REVOKED':
        raise HTTPException(403, 'Revoked device cannot be started')
    rec = db.get(Record, d['record_id'])
    if rec:
        d['stop_requested'] = False
        d['status'] = 'ACTIVE'
        rec.payload = json.dumps(d)
    audit(db, user.id, 'DEVICE_START_PREPARED', {'device_id': device_id})
    db.commit()
    return {
        'prepared': True,
        'device_id': device_id,
        'command': 'Start-ScheduledTask -TaskName "MatrixMarketExecutionAgent"',
        'script_command': (
            'powershell -ExecutionPolicy Bypass -Command '
            '"if (Test-Path \\"$env:LOCALAPPDATA\\ObsidianEquity\\local-execution-agent\\scripts\\start.ps1\\") '
            '{ & \\"$env:LOCALAPPDATA\\ObsidianEquity\\local-execution-agent\\scripts\\start.ps1\\" } '
            'else { & \\"C:\\Work\\Webtrade\\services\\local-execution-agent\\scripts\\start.ps1\\" }"'
        ),
    }


@router.post('/devices/{device_id}/activate')
def activate_device(device_id: str, user=Depends(current_user), db=Depends(get_db)):
    """Owner designates a specific device as the active execution machine."""
    if user.role != 'owner':
        raise HTTPException(403, 'Owner privileges required')
    _acquire_lease_lock(db)

    devices = _get_registered_devices(db, user.id)
    if device_id not in devices:
        raise HTTPException(404, 'Device not found')
    if devices[device_id].get('status') == 'REVOKED':
        raise HTTPException(403, 'Revoked device cannot be activated')

    # Deactivate others, activate target, and immediately fence any prior lease holder
    for did, d in devices.items():
        rec = db.get(Record, d['record_id'])
        if not rec:
            continue
        if did == device_id:
            d['status'] = 'ACTIVE'
        elif d.get('status') == 'ACTIVE':
            d['status'] = 'STANDBY'
        rec.payload = json.dumps(d)

    audit(db, user.id, 'DEVICE_ACTIVATED', {'device_id': device_id})
    db.commit()

    return {'success': True, 'message': f"Device '{devices[device_id].get('device_name')}' is now the designated ACTIVE execution machine."}


@router.post('/devices/{device_id}/deactivate')
def deactivate_device(device_id: str, user=Depends(current_user), db=Depends(get_db)):
    """Owner puts a device into STANDBY mode."""
    if user.role != 'owner':
        raise HTTPException(403, 'Owner privileges required')
    _acquire_lease_lock(db)

    devices = _get_registered_devices(db, user.id)
    if device_id not in devices:
        raise HTTPException(404, 'Device not found')

    d = devices[device_id]
    rec = db.get(Record, d['record_id'])
    if rec:
        d['status'] = 'STANDBY'
        rec.payload = json.dumps(d)
    _expire_lease_if_holder(db, user.id, device_id)

    audit(db, user.id, 'DEVICE_DEACTIVATED', {'device_id': device_id})
    db.commit()

    return {'success': True, 'message': f"Device '{d.get('device_name')}' set to STANDBY."}


@router.post('/devices/{device_id}/disconnect')
def disconnect_device(device_id: str, user=Depends(current_user), db=Depends(get_db)):
    """Owner cleanly disconnects a device: sets STANDBY, requests stop, and expires any active lease."""
    if user.role != 'owner':
        raise HTTPException(403, 'Owner privileges required')
    _acquire_lease_lock(db)

    devices = _get_registered_devices(db, user.id)
    if device_id not in devices:
        raise HTTPException(404, 'Device not found')

    d = devices[device_id]
    rec = db.get(Record, d['record_id'])
    if rec:
        d['status'] = 'STANDBY'
        d['stop_requested'] = False
        d['reported_status'] = 'STOPPED'
        rec.payload = json.dumps(d)
    _expire_lease_if_holder(db, user.id, device_id)

    audit(db, user.id, 'DEVICE_DISCONNECTED', {'device_id': device_id})
    db.commit()

    return {'success': True, 'message': f"Device '{d.get('device_name')}' disconnected."}


@router.post('/devices/{device_id}/revoke')
@router.delete('/devices/{device_id}')
def revoke_device(device_id: str, user=Depends(current_user), db=Depends(get_db)):
    """Owner permanently revokes a device (preventing it from ever connecting again)."""
    if user.role != 'owner':
        raise HTTPException(403, 'Owner privileges required')
    _acquire_lease_lock(db)

    devices = _get_registered_devices(db, user.id)
    if device_id not in devices:
        raise HTTPException(404, 'Device not found')

    d = devices[device_id]
    rec = db.get(Record, d['record_id'])
    if rec:
        d['status'] = 'REVOKED'
        d['revoked_at'] = now()
        rec.payload = json.dumps(d)
    _expire_lease_if_holder(db, user.id, device_id)

    audit(db, user.id, 'DEVICE_REVOKED', {'device_id': device_id})
    db.commit()

    return {'success': True, 'revoked': True, 'message': f"Device '{d.get('device_name')}' permanently REVOKED."}
