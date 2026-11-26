"""Regression & end-to-end tests for production readiness, lease fencing, IP checks, and health."""
import json
import os
import sys
from pathlib import Path

from sqlalchemy import select

# Ensure local-execution-agent is importable
AGENT_DIR = Path(__file__).resolve().parents[2] / 'local-execution-agent'
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))


def test_health_endpoint_reflects_actual_live_flags(client):
    """Part 9: /api/health must never hardcode live_enabled=True."""
    from app.config import settings

    res = client.get('/api/health')
    assert res.status_code == 200
    body = res.json()
    assert body['database'] == 'ok'
    assert body['live_enabled'] is bool(settings.live_trading_enabled)
    assert body['live_fo_enabled'] is bool(settings.live_fo_enabled)
    assert body['external_user_live_trading_enabled'] is bool(settings.external_user_live_trading_enabled)
    assert body['live_enabled'] is False


def test_lease_contract_matches_execution_manager(client, logged, monkeypatch, tmp_path):
    """Part 3: agent_api.py lease contract and ExecutionManager._ensure_lease() must agree."""
    from agent.bootstrap import AgentConfig
    from agent.execution_manager import ExecutionManager

    pair = logged.post('/api/agent/pairing-token').json()
    reg = client.post('/api/agent/register', json={
        'pairing_token': pair['pairing_token'],
        'device_id': 'dev-contract-1',
        'device_name': 'Laptop-Contract',
        'public_ip': '136.185.14.223',
    }).json()
    assert reg['assigned_role'] == 'ACTIVE'

    cfg = AgentConfig(
        base_dir=tmp_path,
        config_dir=tmp_path,
        logs_dir=tmp_path,
        device_id='dev-contract-1',
        device_name='Laptop-Contract',
        api_origin='http://testserver',
        agent_token=reg['agent_token'],
        whitelisted_public_ip='136.185.14.223',
    )
    mgr = ExecutionManager(cfg)
    monkeypatch.setattr(mgr.client, 'acquire_execution_lease', lambda: client.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'dev-contract-1'},
        headers={'X-Agent-Token': reg['agent_token']},
    ).json())

    assert mgr._ensure_lease() is True
    assert mgr.has_lease is True
    assert mgr.fencing_token >= 1
    assert os.environ.get('AGENT_FENCING_TOKEN') == str(mgr.fencing_token)
    os.environ.pop('AGENT_FENCING_TOKEN', None)


def test_deactivation_and_revocation_immediately_fence_lease(client, logged, database):
    """Part 3: Deactivating or revoking a device immediately expires its active lease."""
    from app.db import Record

    p1 = logged.post('/api/agent/pairing-token').json()
    r1 = client.post('/api/agent/register', json={
        'pairing_token': p1['pairing_token'],
        'device_id': 'dev-alpha',
        'device_name': 'Alpha',
    }).json()

    acq = client.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'dev-alpha'},
        headers={'X-Agent-Token': r1['agent_token']},
    ).json()
    assert acq['acquired'] is True
    assert acq['status'] == 'ACTIVE'
    assert acq['is_fenced_leader'] is True

    # Deactivate Alpha -> active lease must be immediately invalidated
    deact = logged.post('/api/agent/devices/dev-alpha/deactivate')
    assert deact.status_code == 200

    with database() as db:
        latest = db.scalar(
            select(Record).where(Record.kind == 'execution_lease').order_by(Record.created.desc()).limit(1)
        )
        payload = json.loads(latest.payload)
        assert payload['active_device_id'] is None
        assert payload['fencing_token'] > acq['fencing_token']


def test_cloud_worker_yields_to_active_lease_and_registered_device(client, logged, database, monkeypatch):
    """Part 3: Cloud Railway worker (AGENT_DEVICE_ID unset) must yield to active local lease and never place live orders."""
    from app.worker import run_once, _verify_execution_ownership

    p1 = logged.post('/api/agent/pairing-token').json()
    r1 = client.post('/api/agent/register', json={
        'pairing_token': p1['pairing_token'],
        'device_id': 'dev-cloud-fence',
        'device_name': 'Laptop-Fence',
    }).json()
    client.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'dev-cloud-fence'},
        headers={'X-Agent-Token': r1['agent_token']},
    )

    monkeypatch.delenv('AGENT_DEVICE_ID', raising=False)
    monkeypatch.delenv('AGENT_FENCING_TOKEN', raising=False)

    # Cloud worker run_once() must yield while local agent holds active lease
    assert run_once(recover=False) is False

    # Even if lease is released, cloud worker must NOT submit live broker orders when a local device is registered
    client.post(
        '/api/agent/lease/release',
        json={'device_id': 'dev-cloud-fence'},
        headers={'X-Agent-Token': r1['agent_token']},
    )
    with database() as db:
        ok_live, reason = _verify_execution_ownership(db, for_live_broker=True)
        assert ok_live is False
        assert 'local execution device' in reason.lower()


def test_fail_closed_public_ip_mismatch_blocks_live_broker_order(client, logged, database, monkeypatch):
    """Part 4: Public IP mismatch against Kite whitelist must block live broker order submission."""
    from app.worker import _verify_execution_ownership

    p1 = logged.post('/api/agent/pairing-token').json()
    r1 = client.post('/api/agent/register', json={
        'pairing_token': p1['pairing_token'],
        'device_id': 'dev-ip-check',
        'device_name': 'Laptop-IP',
    }).json()
    acq = client.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'dev-ip-check'},
        headers={'X-Agent-Token': r1['agent_token']},
    ).json()

    monkeypatch.setenv('AGENT_DEVICE_ID', 'dev-ip-check')
    monkeypatch.setenv('AGENT_FENCING_TOKEN', str(acq['fencing_token']))
    monkeypatch.setenv('AGENT_WHITELISTED_IP', '136.185.14.223')

    with database() as db:
        # Matching IP -> allowed
        monkeypatch.setenv('AGENT_PUBLIC_IP', '136.185.14.223')
        ok_match, _ = _verify_execution_ownership(db, for_live_broker=True)
        assert ok_match is True

        # Mismatched IP -> blocked fail-closed
        monkeypatch.setenv('AGENT_PUBLIC_IP', '198.51.100.99')
        ok_mismatch, reason = _verify_execution_ownership(db, for_live_broker=True)
        assert ok_mismatch is False
        assert 'mismatch' in reason.lower()
