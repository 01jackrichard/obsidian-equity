"""Integration tests for Execution Agent Cloud API (pairing, heartbeat, leases, and device control)."""
import json
from datetime import datetime, timedelta, timezone
from app.db import Record


def test_pairing_token_and_device_registration(logged, client):
    # 1. Owner generates pairing token
    res = logged.post('/api/agent/pairing-token')
    assert res.status_code == 200, res.text
    data = res.json()
    pairing_token = data['pairing_token']
    assert bool(pairing_token) and len(pairing_token) >= 32

    # 2. Local Device registers with Cloud API using pairing token
    device_id = "test-device-uuid-101"
    reg_payload = {
        'pairing_token': pairing_token,
        'device_id': device_id,
        'device_name': 'Lenovo-LOQ-Trader',
        'agent_version': '1.0.0',
        'public_ip': '157.51.80.121',
        'os_info': 'Windows 11 (AMD64)',
    }
    res_reg = client.post('/api/agent/register', json=reg_payload)
    assert res_reg.status_code == 200, res_reg.text
    reg_data = res_reg.json()
    assert reg_data['device_id'] == device_id
    assert 'agent_token' in reg_data
    agent_token = reg_data['agent_token']

    # 3. Attempting to reuse the pairing token must fail (single-use)
    res_reuse = client.post('/api/agent/register', json=reg_payload)
    assert res_reuse.status_code == 400

    # 4. Device sends heartbeat with X-Agent-Token
    hb_payload = {
        'device_id': device_id,
        'status': 'ONLINE',
        'agent_version': '1.0.0',
        'public_ip': '157.51.80.121',
        'active_sessions_count': 2,
        'broker_connected': True,
        'metrics': {'uptime_seconds': 3600},
    }
    res_hb = client.post('/api/agent/heartbeat', json=hb_payload, headers={'X-Agent-Token': agent_token})
    assert res_hb.status_code == 200, res_hb.text
    assert res_hb.json()['acknowledged'] is True

    # 5. Owner lists devices on dashboard
    res_list = logged.get('/api/agent/devices')
    assert res_list.status_code == 200, res_list.text
    devices = res_list.json()['devices']
    found = [d for d in devices if d['device_id'] == device_id]
    assert len(found) == 1
    assert found[0]['device_name'] == 'Lenovo-LOQ-Trader'
    assert found[0]['public_ip'] == '157.51.80.121'
    assert found[0]['broker_connected'] is True


def test_lease_acquisition_and_fencing(logged, client):
    # Setup device 1
    token1 = logged.post('/api/agent/pairing-token').json()['pairing_token']
    res1 = client.post('/api/agent/register', json={
        'pairing_token': token1,
        'device_id': 'fenced-node-alpha',
        'device_name': 'Alpha-Machine',
    }).json()
    agent_token1 = res1['agent_token']

    # Setup device 2
    token2 = logged.post('/api/agent/pairing-token').json()['pairing_token']
    res2 = client.post('/api/agent/register', json={
        'pairing_token': token2,
        'device_id': 'fenced-node-beta',
        'device_name': 'Beta-Machine',
    }).json()
    agent_token2 = res2['agent_token']

    # Activate Alpha
    res_act = logged.post('/api/agent/devices/fenced-node-alpha/activate')
    assert res_act.status_code == 200

    # Alpha acquires 30s exclusive lease
    res_lease1 = client.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'fenced-node-alpha'},
        headers={'X-Agent-Token': agent_token1},
    )
    assert res_lease1.status_code == 200
    data_lease1 = res_lease1.json()
    assert data_lease1['acquired'] is True
    assert data_lease1['active_device_id'] == 'fenced-node-alpha'
    fencing_token_alpha = data_lease1['fencing_token']

    # Activate Beta
    logged.post('/api/agent/devices/fenced-node-beta/activate')

    # Beta attempts to acquire lease while Alpha still holds it -> Must be rejected!
    res_lease2 = client.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'fenced-node-beta'},
        headers={'X-Agent-Token': agent_token2},
    )
    assert res_lease2.status_code == 200
    data_lease2 = res_lease2.json()
    assert data_lease2['acquired'] is False
    assert data_lease2['active_device_id'] == 'fenced-node-alpha'

    # Alpha gracefully releases lease on shutdown
    res_rel = client.post(
        '/api/agent/lease/release',
        json={'device_id': 'fenced-node-alpha'},
        headers={'X-Agent-Token': agent_token1},
    )
    assert res_rel.status_code == 200
    assert res_rel.json()['released'] is True

    # Now Beta can acquire the lease!
    res_lease2_now = client.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'fenced-node-beta'},
        headers={'X-Agent-Token': agent_token2},
    )
    assert res_lease2_now.status_code == 200
    data_lease2_now = res_lease2_now.json()
    assert data_lease2_now['acquired'] is True
    assert data_lease2_now['active_device_id'] == 'fenced-node-beta'
    assert data_lease2_now['fencing_token'] > fencing_token_alpha


def test_device_deactivation_and_revocation(logged, client):
    token = logged.post('/api/agent/pairing-token').json()['pairing_token']
    res = client.post('/api/agent/register', json={
        'pairing_token': token,
        'device_id': 'to-be-revoked-node',
        'device_name': 'Old-Node',
    }).json()
    agent_token = res['agent_token']

    # Put in standby
    logged.post('/api/agent/devices/to-be-revoked-node/deactivate')

    # Revoke device
    res_del = logged.delete('/api/agent/devices/to-be-revoked-node')
    assert res_del.status_code == 200
    assert res_del.json()['revoked'] is True

    # Revoked device's heartbeat must be rejected
    res_hb = client.post(
        '/api/agent/heartbeat',
        json={'device_id': 'to-be-revoked-node'},
        headers={'X-Agent-Token': agent_token},
    )
    assert res_hb.status_code == 403
