"""Cloud API endpoints for Portable Local Execution Agent management, pairing, heartbeats, and leases."""
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, HTTPException, Request, Header
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, text

from .db import Record, Token, Heartbeat, User, TradingSession, get_db
from .auth import current_user, audit, digest, issue_token, consume, now, expiry
from .schemas import Strict

router = APIRouter(prefix='/api/agent', tags=['Execution Agent'])


class DeviceRegisterInput(Strict):
    pairing_token: str
    device_id: str
    device_name: str
    agent_version: str = '1.0.0'
    public_ip: Optional[str] = None
    os_info: Optional[str] = None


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
        'reported_status': 'STOPPED',
        'registered_at': now(),
        'last_heartbeat': None,
    }

    # Remove any prior record with same device_id
    if body.device_id in devices:
        old_rec = db.get(Record, devices[body.device_id]['record_id'])
        if old_rec:
            db.delete(old_rec)

    db.add(Record(user_id=user.id, kind='execution_device', payload=json.dumps(device_data)))
    audit(db, user.id, 'DEVICE_REGISTERED', {'device_id': body.device_id, 'device_name': body.device_name, 'ip': detected_ip})
    db.commit()

    return {
        'device_id': body.device_id,
        'agent_token': agent_token,
        'status': device_data['status'],
        'message': f"Device '{body.device_name}' paired successfully.",
        'assigned_role': 'ACTIVE' if is_first_device else 'STANDBY',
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
                is_online = (now_dt - last_hb_dt).total_seconds() < 30
            except Exception:
                pass

        is_lease_holder = (lease.get('active_device_id') == dev_id)
        reported = str(d.get('reported_status') or '').upper()
        metrics = d.get('metrics') or {}

        if d.get('status') == 'REVOKED':
            effective_status = 'REVOKED'
        elif not is_online or reported == 'STOPPED':
            effective_status = 'STOPPED'
        elif reported == 'ERROR' or metrics.get('critical_error') or metrics.get('ip_mismatch'):
            effective_status = 'ERROR'
        elif d.get('stop_requested') or reported == 'STOPPING':
            effective_status = 'STOPPING'
        elif is_lease_holder and reported in {'ACTIVE', 'ONLINE', ''}:
            effective_status = 'ACTIVE'
        elif reported == 'STARTING':
            effective_status = 'STARTING'
        else:
            effective_status = 'CONNECTED'

        result.append({
            'device_id': dev_id,
            'device_name': d.get('device_name', 'Unknown'),
            'agent_version': d.get('agent_version', '1.0.0'),
            'os_info': d.get('os_info', 'Windows'),
            'public_ip': d.get('public_ip', '—'),
            'status': effective_status,
            'configured_role': d.get('status', 'STANDBY'),
            'is_lease_holder': is_lease_holder,
            'stop_requested': bool(d.get('stop_requested')),
            'broker_connected': d.get('broker_connected', False),
            'active_sessions_count': d.get('active_sessions_count', 0),
            'last_heartbeat': last_hb_str,
            'registered_at': d.get('registered_at'),
            'metrics': metrics,
        })

    # Active authorized strategies and last user authorization time
    terminal_states = {'COMPLETED', 'STOPPED', 'FAILED', 'MANUAL_INTERVENTION_REQUIRED'}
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
    terminal_states = {'COMPLETED', 'STOPPED', 'FAILED', 'MANUAL_INTERVENTION_REQUIRED'}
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
    try:
        from .market_feed import get_active_kite_adapter
        adapter, conn = get_active_kite_adapter(db, user_id)
        if adapter and conn:
            broker_checked = True
            for o in (adapter.orders() or []):
                st = str(o.get('status', '')).upper()
                if st in {'OPEN', 'TRIGGER PENDING', 'PUT ORDER REQ RECEIVED', 'VALIDATION PENDING', 'OPEN PENDING', 'MODIFY PENDING'}:
                    open_orders.append({
                        'order_id': o.get('order_id'),
                        'tradingsymbol': o.get('tradingsymbol'),
                        'status': st,
                        'quantity': o.get('quantity'),
                    })
            pos_res = adapter.positions() or {}
            net_positions = pos_res.get('net', []) if isinstance(pos_res, dict) else []
            for p in net_positions:
                qty = int(p.get('quantity', 0) or 0)
                if qty != 0:
                    open_positions.append({
                        'tradingsymbol': p.get('tradingsymbol'),
                        'exchange': p.get('exchange'),
                        'quantity': qty,
                        'pnl': p.get('pnl', 0),
                    })
    except Exception as exc:
        broker_error = str(exc)

    safe_to_stop = (
        len(active_strategies) == 0
        and len(open_orders) == 0
        and len(open_positions) == 0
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

    return {
        'safe_to_stop': safe_to_stop,
        'active_strategies': active_strategies,
        'open_orders': open_orders,
        'open_positions': open_positions,
        'broker_checked': broker_checked,
        'broker_error': broker_error,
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
        'script_command': 'powershell -ExecutionPolicy Bypass -File "C:\\Work\\Webtrade\\services\\local-execution-agent\\scripts\\start.ps1"',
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
