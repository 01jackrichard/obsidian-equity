"""Tests for User-Controlled Execution Mode: states, safe-stop, explicit authorization, and cloud worker guardrails."""
import json
from datetime import datetime, timedelta, timezone


def test_registered_device_starts_stopped_not_active(client, logged):
    """Registered device without a live heartbeat must display STOPPED, never ACTIVE."""
    pair = logged.post('/api/agent/pairing-token').json()
    reg = client.post('/api/agent/register', json={
        'pairing_token': pair['pairing_token'],
        'device_id': 'dev-uc-1',
        'device_name': 'Laptop-UC',
    }).json()
    assert reg['device_id'] == 'dev-uc-1'

    devs = logged.get('/api/agent/devices').json()['devices']
    assert len(devs) == 1
    assert devs[0]['status'] == 'STOPPED'
    assert devs[0]['is_lease_holder'] is False


def test_agent_state_lifecycle_and_safe_stop_with_exposure_gate(client, logged, database):
    """States transition STARTING -> CONNECTED -> ACTIVE -> STOPPING -> STOPPED, and stop refuses 409 on active exposure."""
    from app.db import Strategy, TradingSession, User
    from sqlalchemy import select

    pair = logged.post('/api/agent/pairing-token').json()
    reg = client.post('/api/agent/register', json={
        'pairing_token': pair['pairing_token'],
        'device_id': 'dev-uc-stop',
        'device_name': 'Laptop-Stop',
    }).json()
    tok = reg['agent_token']

    # STARTING
    client.post('/api/agent/heartbeat', json={'device_id': 'dev-uc-stop', 'status': 'STARTING'}, headers={'X-Agent-Token': tok})
    assert logged.get('/api/agent/devices').json()['devices'][0]['status'] == 'STARTING'

    # CONNECTED (no lease yet)
    client.post('/api/agent/heartbeat', json={'device_id': 'dev-uc-stop', 'status': 'CONNECTED'}, headers={'X-Agent-Token': tok})
    assert logged.get('/api/agent/devices').json()['devices'][0]['status'] == 'CONNECTED'

    # Acquire lease + ACTIVE
    client.post('/api/agent/lease/acquire', json={'device_id': 'dev-uc-stop'}, headers={'X-Agent-Token': tok})
    client.post('/api/agent/heartbeat', json={'device_id': 'dev-uc-stop', 'status': 'ACTIVE'}, headers={'X-Agent-Token': tok})
    devs = logged.get('/api/agent/devices').json()
    assert devs['devices'][0]['status'] == 'ACTIVE'
    assert devs['devices'][0]['is_lease_holder'] is True

    # Create an active authorized strategy session -> stop without confirmation must return 409
    with database.begin() as db:
        u = db.scalar(select(User).limit(1))
        st = Strategy(user_id=u.id, name='UC Test', config='{"symbol":"SYNTH","mode":"paper"}')
        db.add(st)
        db.flush()
        sess = TradingSession(
            user_id=u.id,
            strategy_id=st.id,
            state='ACTIVE',
            snapshot='{"symbol":"SYNTH","mode":"paper"}',
            data=json.dumps({'explicitly_authorized': True, 'authorized_at': datetime.now(timezone.utc).isoformat()}),
        )
        db.add(sess)

    chk = logged.get('/api/agent/devices/dev-uc-stop/stop-check').json()
    assert chk['safe_to_stop'] is False
    assert len(chk['active_strategies']) == 1

    res_409 = logged.post('/api/agent/devices/dev-uc-stop/stop', json={'confirm_with_exposure': False})
    assert res_409.status_code == 409

    # Confirm with exposure -> succeeds and sets stop_requested
    res_ok = logged.post('/api/agent/devices/dev-uc-stop/stop', json={'confirm_with_exposure': True})
    assert res_ok.status_code == 200
    hb = client.post('/api/agent/heartbeat', json={'device_id': 'dev-uc-stop', 'status': 'STOPPING'}, headers={'X-Agent-Token': tok}).json()
    assert hb['stop_requested'] is True

    # Final STOPPED heartbeat clears stop_requested and shows STOPPED
    client.post('/api/agent/heartbeat', json={'device_id': 'dev-uc-stop', 'status': 'STOPPED'}, headers={'X-Agent-Token': tok})
    assert logged.get('/api/agent/devices').json()['devices'][0]['status'] == 'STOPPED'


def test_unauthorized_live_session_and_cloud_worker_live_block(database, users, monkeypatch):
    """Unauthorized live sessions must never execute, and cloud worker can never submit live broker orders."""
    from app.db import Strategy, TradingSession, User
    from app.worker import run_once, _verify_execution_ownership
    from sqlalchemy import select

    monkeypatch.delenv('AGENT_DEVICE_ID', raising=False)
    monkeypatch.delenv('AGENT_FENCING_TOKEN', raising=False)
    monkeypatch.setenv('RAILWAY_ENVIRONMENT', 'production')

    with database.begin() as db:
        u = db.scalar(select(User).limit(1))
        ok_live, reason = _verify_execution_ownership(db, for_live_broker=True)
        assert ok_live is False
        assert 'not permitted' in reason.lower()

        now = datetime.now(timezone.utc)
        snap = json.dumps({
            'name': 'Unauthorized Live',
            'market': 'equity',
            'exchange': 'NSE',
            'mode': 'live',
            'confirm_live': True,
            'symbol': 'RELIANCE',
            'start_at': now.isoformat(),
            'stop_entry_at': (now + timedelta(minutes=5)).isoformat(),
            'exit_at': (now + timedelta(minutes=10)).isoformat(),
            'target': '100',
            'max_loss': '50',
            'max_position_value': '100000',
            'per_trade_loss': '50',
        })
        st = Strategy(user_id=u.id, name='Unauth Live', config=snap)
        db.add(st)
        db.flush()
        sess = TradingSession(user_id=u.id, strategy_id=st.id, state='DRAFT', snapshot=snap, data='{}')
        db.add(sess)
        db.flush()
        sess_id = sess.id

    run_once(recover=False)
    with database() as db:
        s = db.get(TradingSession, sess_id)
        assert s.state == 'STOPPED'
        assert json.loads(s.data)['protective_action'] == 'UNAUTHORIZED_LIVE_SESSION'
