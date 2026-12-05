"""Targeted regressions for Start Execution, cloud-worker live isolation, fencing, GTT, and multi-exit reconciliation."""
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.brokers import BrokerError, OwnedBroker
from app.config import settings
from app.db import BrokerConnection, Record, TradingSession
from app.gtt_helper import describe_gtt_support, is_gtt_eligible
from app.worker import _confirm_broker_flat, run_once


def _live_strategy_payload():
    now = datetime.now(timezone.utc)
    return {
        'name': 'Live Flow Repair Test',
        'market': 'equity',
        'exchange': 'NSE',
        'symbol': 'RELIANCE',
        'side': 'BUY',
        'quantity': 10,
        'product': 'CNC',
        'target': '100',
        'max_loss': '50',
        'per_trade_loss': '50',
        'start_at': (now - timedelta(seconds=10)).isoformat(),
        'stop_entry_at': (now + timedelta(minutes=5)).isoformat(),
        'exit_at': (now + timedelta(minutes=15)).isoformat(),
        'condition_type': 'PRICE_GTE',
        'entry_rule': {'operator': 'gte', 'threshold': '1000'},
        'mode': 'live',
        'confirm_live': True,
    }


def test_start_execution_warns_when_only_connection_monitor_running(logged, client, database, users, monkeypatch):
    u1, _ = users
    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'execution_journal_ready', True)
    monkeypatch.setattr('app.main.get_active_kite_adapter', lambda db, uid: (object(), 'conn'))

    # Pair a device and send a connection-only heartbeat
    pair_res = logged.post('/api/agent/pairing-token')
    assert pair_res.status_code == 200
    reg_res = client.post('/api/agent/register', json={
        'pairing_token': pair_res.json()['pairing_token'],
        'device_id': 'conn-only-dev-01',
        'device_name': 'Node-Lucille',
        'agent_version': '1.0.0',
        'public_ip': '136.185.14.223',
    })
    assert reg_res.status_code == 200
    tok = reg_res.json()['agent_token']

    hb_res = client.post('/api/agent/heartbeat', json={
        'device_id': 'conn-only-dev-01',
        'status': 'CONNECTED',
        'public_ip': '136.185.14.223',
        'broker_connected': False,
        'metrics': {'connection_only': True, 'execution_enabled': False},
    }, headers={'X-Agent-Token': tok})
    assert hb_res.status_code == 200

    devs = logged.get('/api/agent/devices').json()['devices']
    assert len(devs) == 1
    assert devs[0]['connection_only'] is True
    assert devs[0]['execution_enabled'] is False
    assert 'connection-only' in devs[0]['readiness_reason'].lower()

    strat_res = logged.post('/api/strategies', json=_live_strategy_payload())
    assert strat_res.status_code == 201
    sess_res = logged.post(
        f"/api/strategies/{strat_res.json()['id']}/sessions",
        headers={'Idempotency-Key': 'conn-only-warn-0001'},
    )
    assert sess_res.status_code == 201
    body = sess_res.json()
    assert body['agent_ready'] is False
    assert 'connection-only' in (body['warning'] or '').lower()


def test_cloud_worker_skips_live_session_without_marking_manual_intervention(logged, database, monkeypatch):
    monkeypatch.delenv('AGENT_DEVICE_ID', raising=False)
    monkeypatch.delenv('AGENT_FENCING_TOKEN', raising=False)
    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'execution_journal_ready', True)
    monkeypatch.setattr('app.main.get_active_kite_adapter', lambda db, uid: (object(), 'conn'))

    strat_res = logged.post('/api/strategies', json=_live_strategy_payload())
    assert strat_res.status_code == 201
    sess_res = logged.post(
        f"/api/strategies/{strat_res.json()['id']}/sessions",
        headers={'Idempotency-Key': 'cloud-skip-live-0001'},
    )
    assert sess_res.status_code == 201
    sess_id = sess_res.json()['id']

    run_once(recover=False)

    with database() as db:
        sess = db.get(TradingSession, sess_id)
        data = json.loads(sess.data or '{}')
        assert sess.state == 'DRAFT'
        assert data.get('blocked_reason') == 'WAITING_FOR_LOCAL_AGENT_LEASE'


def test_gtt_support_covers_bfo_and_explains_mis_cds():
    assert is_gtt_eligible('BFO', 'NRML') is True
    ok_bfo, _ = describe_gtt_support('BFO', 'NRML')
    assert ok_bfo is True

    ok_mis, reason_mis = describe_gtt_support('NFO', 'MIS')
    assert ok_mis is False
    assert 'MIS' in reason_mis

    ok_cds, reason_cds = describe_gtt_support('CDS', 'NRML')
    assert ok_cds is False
    assert 'CDS' in reason_cds


def test_confirm_broker_flat_supports_multi_order_exits():
    class MultiExitAdapter:
        def trades(self):
            return [
                {'order_id': 'EXIT1', 'trade_id': 'T1', 'exchange': 'NSE', 'tradingsymbol': 'RELIANCE', 'transaction_type': 'SELL', 'quantity': 4},
                {'order_id': 'EXIT2', 'trade_id': 'T2', 'exchange': 'NSE', 'tradingsymbol': 'RELIANCE', 'transaction_type': 'SELL', 'quantity': 6},
            ]

        def positions(self):
            return {'net': [{'exchange': 'NSE', 'tradingsymbol': 'RELIANCE', 'product': 'CNC', 'quantity': 0}]}

    class Cfg:
        side = 'BUY'
        exchange = 'NSE'
        product = 'CNC'

    assert _confirm_broker_flat(
        MultiExitAdapter(),
        Cfg(),
        'RELIANCE',
        {'entered': 10, 'exit_order_id': 'EXIT2', 'exit_order_ids': ['EXIT1', 'EXIT2']},
    ) is True
