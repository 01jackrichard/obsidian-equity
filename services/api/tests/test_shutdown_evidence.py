"""Shutdown must not mistake missing broker evidence for zero exposure."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.agent_api import _evaluate_stop_exposure
from app.db import BrokerConnection, Heartbeat, OrderIntent, Strategy, TradingSession


@pytest.mark.parametrize('orders,positions', [
    ([], {'net': []}),
    ([{'status': 'CANCEL PENDING'}], {'net': []}),
    (None, {'net': []}),
    ([], {}),
    ([], {'net': [{'tradingsymbol': 'X'}]}),
])
def test_stop_requires_complete_broker_evidence(database, users, monkeypatch, orders, positions):
    adapter = SimpleNamespace(orders=lambda: orders, positions=lambda: positions)
    monkeypatch.setattr('app.market_feed.get_active_kite_adapter', lambda *args: (adapter, object()))
    with database.begin() as db:
        db.add(BrokerConnection(user_id=users[0], account='test', encrypted_token='unused', expires='2099'))
    with database() as db:
        result = _evaluate_stop_exposure(db, users[0])
    assert result['safe_to_stop'] == (orders == [] and positions == {'net': []})


def test_expired_broker_is_not_flat(database, users, monkeypatch):
    monkeypatch.setattr('app.market_feed.get_active_kite_adapter', lambda *args: (None, None))
    with database.begin() as db:
        db.add(BrokerConnection(user_id=users[0], account='expired', encrypted_token='unused', expires='2000'))
    with database() as db:
        result = _evaluate_stop_exposure(db, users[0])
    assert not result['safe_to_stop']
    assert not result['broker_checked']


def test_manual_session_and_detached_intent_block_stop(database, users, monkeypatch):
    monkeypatch.setattr('app.market_feed.get_active_kite_adapter', lambda *args: (None, None))
    with database.begin() as db:
        strategy = Strategy(user_id=users[0], name='recovery', config='{}')
        db.add(strategy)
        db.flush()
        db.add(TradingSession(user_id=users[0], strategy_id=strategy.id,
                             state='MANUAL_INTERVENTION_REQUIRED', snapshot='{}', data='{}'))
        db.add(OrderIntent(account='test', user_id=users[0], session_id='rolled-back-session',
                           signal_id='unknown', tag='unknown', request='{}', state='SUBMISSION_UNKNOWN'))
    with database() as db:
        result = _evaluate_stop_exposure(db, users[0])
        assert not result['safe_to_stop']
        assert len(result['active_strategies']) == 1
        assert result['unresolved_intents_count'] == 1
        other = _evaluate_stop_exposure(db, users[1])
        assert other['safe_to_stop']
        assert other['unresolved_intents_count'] == 0


@pytest.mark.parametrize('timestamp', ['invalid', '2026-01-01T00:00:00',
    (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()])
def test_health_rejects_invalid_or_future_heartbeat(client, database, timestamp):
    with database.begin() as db:
        db.add(Heartbeat(id='paper-worker', updated=timestamp))
    response = client.get('/api/health')
    assert response.status_code == 200
    payload = response.json()
    assert payload['worker'] == 'unavailable'
    assert payload['worker_role'] == 'paper'
    assert payload['live_execution'] == 'requires_account_and_agent_verification'
