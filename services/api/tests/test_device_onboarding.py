"""Comprehensive tests for One-Click Device Onboarding API, provisioning, and lifecycle."""
import hashlib
import io
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography.fernet import Fernet

from app.config import settings
from app.db import Record, Token
from app.auth import digest


def test_enrollment_lifecycle_and_bundle_integrity(logged, client, monkeypatch):
    """Scenario 1: Successful new device enrollment, installer download, bundle SHA-256, and CONNECTED state."""
    fkey = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, 'encryption_key', fkey)
    monkeypatch.setattr(settings, 'agent_database_url', 'postgresql+psycopg://execution_agent:test@maglev.proxy.rlwy.net:48269/railway?sslmode=require')

    # 1. Owner creates enrollment
    res = logged.post('/api/agent/enrollments', json={'device_name': 'Node-Design'})
    assert res.status_code == 200, res.text
    enr = res.json()
    eid = enr['enrollment_id']
    etok = enr['enrollment_token']
    assert enr['stage'] == 'AWAITING_INSTALLER'
    assert enr['steps']['device_registration'] == 'done'
    assert 'database_url' not in json.dumps(enr)
    assert fkey not in json.dumps(enr)

    # 2. Download Windows .cmd installer (must not contain DB URL or Fernet key)
    inst = logged.post(f'/api/agent/enrollments/{eid}/installer', json={'enrollment_token': etok})
    assert inst.status_code == 200
    assert 'ObsidianEquity-Setup-Node-Design.cmd' in inst.headers.get('content-disposition', '')
    assert b'execution_agent:test' not in inst.content
    assert fkey.encode() not in inst.content

    # 3. Download bundle.zip and verify SHA-256 header
    b_res = client.get('/api/agent/bundle.zip')
    assert b_res.status_code == 200
    expected_sha = b_res.headers['x-bundle-sha256']
    assert hashlib.sha256(b_res.content).hexdigest() == expected_sha
    with zipfile.ZipFile(io.BytesIO(b_res.content)) as zf:
        names = set(zf.namelist())
        assert 'local-execution-agent/agent/main.py' in names
        assert 'api/app/worker.py' in names

    # 4. Installer reports early progress via X-Enrollment-Token
    prog = client.post(
        f'/api/agent/enrollments/{eid}/progress',
        json={'stage': 'INSTALLING_AGENT', 'steps': {'agent_installation': 'done'}},
        headers={'X-Enrollment-Token': etok},
    )
    assert prog.status_code == 200

    # 5. Device registers and receives provisioned credentials over HTTPS
    reg = client.post('/api/agent/register', json={
        'pairing_token': etok,
        'device_id': 'node-design-test-id',
        'device_name': 'Node-Design',
        'public_ip': '136.185.14.223',
        'os_info': 'Windows 11 (AMD64)',
        'enrollment_id': eid,
    })
    assert reg.status_code == 200, reg.text
    reg_data = reg.json()
    agent_token = reg_data['agent_token']
    assert reg_data['provisioned_credentials']['fernet_key'] == fkey
    assert 'sslmode=require' in reg_data['provisioned_credentials']['database_url']

    # Before first heartbeat, device must show PAIRED (not CONNECTED)
    devs_before = logged.get('/api/agent/devices').json()['devices']
    nd_before = next(d for d in devs_before if d['device_id'] == 'node-design-test-id')
    assert nd_before['status'] == 'PAIRED'

    # 6. Initial idle heartbeat transitions device to CONNECTED (or ACTIVE if first device)
    hb = client.post(
        '/api/agent/heartbeat',
        json={
            'device_id': 'node-design-test-id',
            'status': 'ONLINE',
            'public_ip': '136.185.14.223',
            'active_sessions_count': 0,
            'broker_connected': False,
            'metrics': {
                'database_status': 'VERIFIED',
                'diagnostics': {'overall_healthy': True, 'checks': [{'name': 'Database Connectivity & TLS', 'status': 'PASS', 'details': 'OK'}]},
            },
        },
        headers={'X-Agent-Token': agent_token},
    )
    assert hb.status_code == 200

    # Mark enrollment completed
    comp = client.post(
        f'/api/agent/enrollments/{eid}/progress',
        json={'stage': 'COMPLETED', 'completed': True, 'steps': {'health_verification': 'done'}},
        headers={'X-Agent-Token': agent_token},
    )
    assert comp.status_code == 200

    enr_status = logged.get(f'/api/agent/enrollments/{eid}').json()
    assert enr_status['stage'] == 'COMPLETED'

    devs_after = logged.get('/api/agent/devices').json()['devices']
    nd_after = next(d for d in devs_after if d['device_id'] == 'node-design-test-id')
    assert nd_after['status'] in {'CONNECTED', 'ACTIVE'}
    assert nd_after['database_status'] == 'VERIFIED'


def test_expired_and_reused_enrollment_credentials(logged, client, database):
    """Scenarios 2 & 3: Expired and reused enrollment credentials are rejected."""
    enr = logged.post('/api/agent/enrollments', json={'device_name': 'Expired-Node'}).json()
    eid = enr['enrollment_id']
    etok = enr['enrollment_token']

    # Force token expiration
    with database() as db:
        tok_row = db.get(Token, digest(etok))
        tok_row.expires = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        for r in db.query(Record).filter(Record.kind == 'device_enrollment').all():
            d = json.loads(r.payload)
            if d.get('enrollment_id') == eid:
                d['expires_at'] = tok_row.expires
                r.payload = json.dumps(d)
        db.commit()

    # Installer download rejected when expired
    inst = logged.post(f'/api/agent/enrollments/{eid}/installer', json={'enrollment_token': etok})
    assert inst.status_code == 400

    # Registration rejected when expired
    reg_exp = client.post('/api/agent/register', json={
        'pairing_token': etok,
        'device_id': 'expired-dev',
        'device_name': 'Expired-Node',
    })
    assert reg_exp.status_code == 400

    # Polling status shows EXPIRED
    st = logged.get(f'/api/agent/enrollments/{eid}').json()
    assert st['stage'] == 'EXPIRED'

    # Reused token test: fresh enrollment -> register once -> second register fails
    enr2 = logged.post('/api/agent/enrollments', json={'device_name': 'SingleUse-Node'}).json()
    r1 = client.post('/api/agent/register', json={
        'pairing_token': enr2['enrollment_token'],
        'device_id': 'single-use-1',
        'device_name': 'SingleUse-Node',
    })
    assert r1.status_code == 200
    r2 = client.post('/api/agent/register', json={
        'pairing_token': enr2['enrollment_token'],
        'device_id': 'single-use-2',
        'device_name': 'SingleUse-Node',
    })
    assert r2.status_code == 400


def test_disconnect_and_reconnect_device(logged, client):
    """Scenario 8: Device disconnection and reconnection preserves registration and toggles status."""
    enr = logged.post('/api/agent/enrollments', json={'device_name': 'Reconnect-Node'}).json()
    reg = client.post('/api/agent/register', json={
        'pairing_token': enr['enrollment_token'],
        'device_id': 'reconnect-dev-1',
        'device_name': 'Reconnect-Node',
    }).json()
    tok = reg['agent_token']

    # Heartbeat -> CONNECTED/ACTIVE
    client.post(
        '/api/agent/heartbeat',
        json={'device_id': 'reconnect-dev-1', 'status': 'ONLINE'},
        headers={'X-Agent-Token': tok},
    )
    # Disconnect via dashboard endpoint
    disc = logged.post('/api/agent/devices/reconnect-dev-1/disconnect')
    assert disc.status_code == 200

    devs = logged.get('/api/agent/devices').json()['devices']
    nd = next(d for d in devs if d['device_id'] == 'reconnect-dev-1')
    assert nd['status'] == 'STOPPED'

    # Reconnect with new heartbeat
    client.post(
        '/api/agent/heartbeat',
        json={'device_id': 'reconnect-dev-1', 'status': 'ONLINE'},
        headers={'X-Agent-Token': tok},
    )
    devs2 = logged.get('/api/agent/devices').json()['devices']
    nd2 = next(d for d in devs2 if d['device_id'] == 'reconnect-dev-1')
    assert nd2['status'] in {'CONNECTED', 'ACTIVE'}


def test_direct_dma_order_routes_through_local_agent(logged, client, database, monkeypatch):
    """Direct DMA /api/broker/order must require an active local agent when a device is registered, and route through it."""
    from unittest.mock import patch
    from app.db import BrokerConnection
    from app.brokers import encrypt
    from agent.bootstrap import AgentConfig
    from agent.execution_manager import ExecutionManager
    import tempfile, threading, time

    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'live_fo_enabled', True)
    monkeypatch.setattr(settings, 'kite_api_key', 'test-kite-key')
    fkey = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, 'encryption_key', fkey)

    class FakeAdapter:
        def place_order(self, **kw):
            return {'order_id': 'ZERODHA-LOCAL-12345'}

    monkeypatch.setattr('app.main.get_active_kite_adapter', lambda db, uid: (FakeAdapter(), True))

    # Register a local device (initially no active lease)
    enr = logged.post('/api/agent/enrollments', json={'device_name': 'DMA-Node'}).json()
    reg = client.post('/api/agent/register', json={
        'pairing_token': enr['enrollment_token'],
        'device_id': 'dma-node-1',
        'device_name': 'DMA-Node',
        'public_ip': '136.185.14.223',
    }).json()
    tok = reg['agent_token']

    # Without active lease -> 409
    res_no_lease = logged.post('/api/broker/order', json={
        'exchange': 'NSE',
        'tradingsymbol': 'RELIANCE',
        'transaction_type': 'BUY',
        'quantity': 1,
        'product': 'MIS',
        'order_type': 'MARKET',
        'confirm_live': True,
    })
    assert res_no_lease.status_code == 409

    # Acquire lease for dma-node-1
    lease = client.post('/api/agent/lease/acquire', json={'device_id': 'dma-node-1'}, headers={'X-Agent-Token': tok}).json()
    assert lease['acquired'] is True
    logged.headers['Idempotency-Key'] = 'direct-order-test-0001'

    # Simulate local agent ticking in background and placing order via mocked adapter
    with tempfile.TemporaryDirectory() as tmp:
        cfg = AgentConfig(
            base_dir=Path(tmp),
            config_dir=Path(tmp),
            logs_dir=Path(tmp),
            device_id='dma-node-1',
            device_name='DMA-Node',
            api_origin='https://web-production-dd552f1c.up.railway.app',
            agent_token=tok,
        )
        mgr = ExecutionManager(cfg)

        mgr.fencing_token = lease['fencing_token']

        class FakeAdapter:
            def place_order(self, **kw):
                return {'order_id': 'ZERODHA-LOCAL-12345'}

        def run_agent_once():
            time.sleep(0.3)
            with patch('app.db.SessionLocal', database), \
                 patch('app.market_feed.get_active_kite_adapter', return_value=(FakeAdapter(), True)):
                mgr._process_direct_orders()

        t = threading.Thread(target=run_agent_once, daemon=True)
        t.start()
        res_ok = logged.post('/api/broker/order', json={
            'exchange': 'NSE',
            'tradingsymbol': 'RELIANCE',
            'transaction_type': 'BUY',
            'quantity': 1,
            'product': 'MIS',
            'order_type': 'MARKET',
            'confirm_live': True,
        })
        t.join(timeout=3)

    assert res_ok.status_code == 200, res_ok.text
    assert res_ok.json()['order_id'] == 'ZERODHA-LOCAL-12345'


def test_kill_switch_does_not_touch_unowned_broker_positions(logged, client, database, monkeypatch):
    """An emergency request must not cancel manual orders or close unfamiliar positions."""
    from unittest.mock import patch
    from agent.bootstrap import AgentConfig
    from agent.execution_manager import ExecutionManager
    import tempfile, threading, time

    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    enr = logged.post('/api/agent/enrollments', json={'device_name': 'Kill-Node'}).json()
    reg = client.post('/api/agent/register', json={
        'pairing_token': enr['enrollment_token'],
        'device_id': 'kill-node-1',
        'device_name': 'Kill-Node',
        'public_ip': '136.185.14.223',
    }).json()
    tok = reg['agent_token']
    lease = client.post('/api/agent/lease/acquire', json={'device_id': 'kill-node-1'}, headers={'X-Agent-Token': tok}).json()
    assert lease['acquired']

    cancelled_ids = []
    placed_exits = []

    class FakeAdapter:
        def orders(self):
            return [{'order_id': 'ORD-OPEN-1', 'status': 'OPEN', 'variety': 'regular'}]
        def cancel_order(self, **kw):
            cancelled_ids.append(kw['order_id'])
            return {'order_id': kw['order_id']}
        def positions(self):
            return {'net': [{'exchange': 'NSE', 'tradingsymbol': 'RELIANCE', 'quantity': 5, 'product': 'MIS'}]}
        def place_order(self, **kw):
            placed_exits.append(kw)
            return {'order_id': 'EXIT-ORD-1'}

    with tempfile.TemporaryDirectory() as tmp:
        cfg = AgentConfig(
            base_dir=Path(tmp),
            config_dir=Path(tmp),
            logs_dir=Path(tmp),
            device_id='kill-node-1',
            device_name='Kill-Node',
            api_origin='https://web-production-dd552f1c.up.railway.app',
            agent_token=tok,
        )
        mgr = ExecutionManager(cfg)
        mgr.fencing_token = lease['fencing_token']

        def run_agent_once():
            time.sleep(0.3)
            with patch('app.db.SessionLocal', database), \
                 patch('app.market_feed.get_active_kite_adapter', return_value=(FakeAdapter(), True)):
                mgr._process_kill_switch_broker()

        t = threading.Thread(target=run_agent_once, daemon=True)
        t.start()
        res = logged.post('/api/positions/square-off-all')
        t.join(timeout=3)

    assert res.status_code == 200, res.text
    data = res.json()
    assert data['broker_cancelled'] == 0
    assert data['broker_squared_off'] == 0
    assert cancelled_ids == []
    assert placed_exits == []
