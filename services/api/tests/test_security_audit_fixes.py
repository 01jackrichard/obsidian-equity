"""Regression tests for security audit fixes in services/api."""
from sqlalchemy import select
from app.db import User


def test_no_hardcoded_default_owner_created(client, database):
    """Ensure lifespan does not seed a hardcoded default owner account."""
    with database() as db:
        admin = db.scalar(select(User).where(User.email == 'admin@obsidianequity.com'))
        assert admin is None


def test_agent_register_is_rate_limited(client):
    """Ensure /api/agent/register is protected by the rate limiter."""
    for i in range(20):
        res = client.post(
            '/api/agent/register',
            json={
                'pairing_token': 'x' * 32,
                'device_id': f'dev-{i}',
                'device_name': f'Node-{i}',
            },
        )
        assert res.status_code == 400
    limited = client.post(
        '/api/agent/register',
        json={
            'pairing_token': 'x' * 32,
            'device_id': 'dev-21',
            'device_name': 'Node-21',
        },
    )
    assert limited.status_code == 429


def test_activate_device_blocks_revoked_and_deactivate_fences_lease(logged):
    """Activating a revoked device must be rejected; deactivating a device must fence its lease."""
    # Pair two devices
    t1 = logged.post('/api/agent/pairing-token').json()['pairing_token']
    r1 = logged.post('/api/agent/register', json={'pairing_token': t1, 'device_id': 'dev-1', 'device_name': 'Primary'}).json()
    t2 = logged.post('/api/agent/pairing-token').json()['pairing_token']
    logged.post('/api/agent/register', json={'pairing_token': t2, 'device_id': 'dev-2', 'device_name': 'Backup'})

    # dev-1 acquires lease
    lease = logged.post(
        '/api/agent/lease/acquire',
        json={'device_id': 'dev-1'},
        headers={'x-agent-token': r1['agent_token']},
    ).json()
    assert lease['acquired'] is True

    # Deactivate dev-1 -> dev-1 lease must be fenced immediately
    deact = logged.post('/api/agent/devices/dev-1/deactivate')
    assert deact.status_code == 200
    devices = logged.get('/api/agent/devices').json()
    assert not devices['active_lease'].get('active_device_id')

    # Revoke dev-1 -> activating dev-1 must fail with 403
    rev = logged.post('/api/agent/devices/dev-1/revoke')
    assert rev.status_code == 200
    act_revoked = logged.post('/api/agent/devices/dev-1/activate')
    assert act_revoked.status_code == 403


def test_market_chart_rejects_invalid_interval(logged):
    """Ensure /api/market/chart validates interval against allowed timeframes."""
    res = logged.get('/api/market/chart?market=equity&symbol=RELIANCE&interval=invalid_tf')
    assert res.status_code == 422
