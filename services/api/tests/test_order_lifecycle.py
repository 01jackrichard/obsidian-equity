import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from cryptography.fernet import Fernet

from app.config import settings
from app.db import BrokerConnection, Record, TradingSession, User
from app.worker import run_once
from app.brokers import BrokerTransportAmbiguous, encrypt


def _live_cfg(**overrides):
    now_t = datetime.now(timezone.utc)
    base = {
        'name': 'Test Live NIFTY',
        'market': 'equity',
        'exchange': 'NSE',
        'mode': 'live',
        'confirm_live': True,
        'symbol': 'RELIANCE',
        'tradingsymbol': 'RELIANCE',
        'contract_type': 'equity',
        'product': 'MIS',
        'side': 'BUY',
        'lots': 1,
        'lot_size': 1,
        'quantity': 10,
        'timeframe': '5m',
        'condition_type': 'IMMEDIATE',
        'start_at': (now_t - timedelta(seconds=5)).isoformat(),
        'stop_entry_at': (now_t + timedelta(minutes=10)).isoformat(),
        'exit_at': (now_t + timedelta(minutes=20)).isoformat(),
        'target': '50',
        'max_loss': '50',
        'per_trade_loss': '50',
        'max_position_value': '100000',
        'slippage': '0',
    }
    base.update(overrides)
    return base


def _setup_live_env(logged, database, users, monkeypatch):
    """Sets up live trading configuration and a connected broker session."""
    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'encryption_key', Fernet.generate_key().decode())

    cfg_res = logged.post('/api/broker/config', json={'api_key': 'k_key', 'api_secret': 'k_sec', 'expected_user': 'USR101'})
    assert cfg_res.status_code == 200

    u1, _ = users
    with database.begin() as db:
        db.add(BrokerConnection(
            user_id=u1,
            account='USR101',
            encrypted_token=encrypt('tok_mock_123'),
            expires=(datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
        ))


def test_pending_order_not_marked_complete_when_polling_expires(logged, database, users, monkeypatch):
    """When broker order remains OPEN after polling window, session must NOT mark it complete."""
    _setup_live_env(logged, database, users, monkeypatch)

    placed_orders = []

    class MockKite:
        def __init__(self):
            self.call_count = 0

        def place_order(self, live_confirmed=False, **kwargs):
            assert live_confirmed is True
            placed_orders.append(kwargs)
            return {'order_id': 'ZRD_PENDING_01'}

        def order_history(self, order_id):
            self.call_count += 1
            # Order stays OPEN with 0 filled quantity
            return [{
                'status': 'OPEN',
                'filled_quantity': 0,
                'pending_quantity': 10,
                'quantity': 10,
                'average_price': 0,
                'status_message': 'Order is pending execution',
            }]

    mock_kite = MockKite()
    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (mock_kite, True))
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': 1300.0,
            'tradingsymbol': 'RELIANCE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    r = logged.post('/api/strategies', json=_live_cfg())
    assert r.status_code == 201
    s = logged.post(f"/api/strategies/{r.json()['id']}/sessions", headers={'idempotency-key': 'pending-order-0001'})
    assert s.status_code == 201
    sid = s.json()['id']

    # Cycle 1: Worker places order, polling window expires while OPEN
    run_once()

    assert len(placed_orders) == 1
    session_data = logged.get('/api/sessions').json()[0]
    assert session_data['state'] == 'ACTIVE'
    # Must NOT be marked as filled
    assert int(session_data['data']['quantity']) == 0
    assert int(session_data['data']['entered']) == 0
    # Must persist active_entry_order with order_id for next cycle
    active_eo = session_data['data'].get('active_entry_order')
    assert active_eo is not None
    assert active_eo['order_id'] == 'ZRD_PENDING_01'
    assert active_eo['filled_quantity'] == 0

    # No trade records should exist since 0 shares were filled
    trades = logged.get('/api/records/trade').json()
    assert len(trades) == 0

    # OPEN order record should be logged
    orders = logged.get('/api/records/order').json()
    assert any(o.get('state') == 'OPEN' for o in orders)


def test_cross_cycle_order_completion(logged, database, users, monkeypatch):
    """An order that was OPEN in cycle 1 becomes COMPLETE in cycle 2 without duplicate submission."""
    _setup_live_env(logged, database, users, monkeypatch)

    placed_orders = []
    order_status = 'OPEN'
    order_filled = 0

    class MockKite:
        def place_order(self, live_confirmed=False, **kwargs):
            placed_orders.append(kwargs)
            return {'order_id': 'ZRD_CROSS_01'}

        def order_history(self, order_id):
            return [{
                'status': order_status,
                'filled_quantity': order_filled,
                'pending_quantity': 10 - order_filled,
                'quantity': 10,
                'average_price': '1300' if order_status == 'COMPLETE' else '0',
            }]

    mock_kite = MockKite()
    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (mock_kite, True))
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': 1300.0,
            'tradingsymbol': 'RELIANCE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    r = logged.post('/api/strategies', json=_live_cfg())
    s = logged.post(f"/api/strategies/{r.json()['id']}/sessions", headers={'idempotency-key': 'cross-cycle-0001'})
    sid = s.json()['id']

    # Cycle 1: Places order, order remains OPEN
    run_once()
    assert len(placed_orders) == 1
    sess = logged.get('/api/sessions').json()[0]
    assert sess['data']['quantity'] == 0
    assert sess['data']['active_entry_order']['order_id'] == 'ZRD_CROSS_01'

    # Cycle 2: Zerodha now reports order is COMPLETE
    order_status = 'COMPLETE'
    order_filled = 10
    run_once()

    # Must NOT have submitted a second order
    assert len(placed_orders) == 1

    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'ACTIVE'
    assert int(sess['data']['quantity']) == 10
    assert int(sess['data']['entered']) == 10
    assert sess['data']['entry_price'] == '1300'
    assert sess['data'].get('active_entry_order') is None

    # Trade record must now exist
    trades = logged.get('/api/records/trade').json()
    assert len(trades) == 1
    assert trades[0]['quantity'] == 10


def test_partial_fill_execution_and_tracking(logged, database, users, monkeypatch):
    """Partially filled orders track actual filled quantity and complete when residual fills."""
    _setup_live_env(logged, database, users, monkeypatch)

    placed_orders = []
    order_status = 'OPEN'
    order_filled = 4

    class MockKite:
        def place_order(self, live_confirmed=False, **kwargs):
            placed_orders.append(kwargs)
            return {'order_id': 'ZRD_PARTIAL_01'}

        def order_history(self, order_id):
            return [{
                'status': order_status,
                'filled_quantity': order_filled,
                'pending_quantity': 10 - order_filled,
                'quantity': 10,
                'average_price': '1302.50',
            }]

    mock_kite = MockKite()
    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (mock_kite, True))
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': 1302.50,
            'tradingsymbol': 'RELIANCE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    r = logged.post('/api/strategies', json=_live_cfg(quantity=10))
    s = logged.post(f"/api/strategies/{r.json()['id']}/sessions", headers={'idempotency-key': 'partial-fill-0001'})

    # Cycle 1: 4 of 10 filled
    run_once()
    sess = logged.get('/api/sessions').json()[0]
    assert int(sess['data']['quantity']) == 4
    assert int(sess['data']['entered']) == 4
    assert sess['data']['entry_price'] == '1302.50'
    assert sess['data']['active_entry_order']['filled_quantity'] == 4

    # Cycle 2: Residual 6 fills, completing total 10
    order_status = 'COMPLETE'
    order_filled = 10
    run_once()

    sess = logged.get('/api/sessions').json()[0]
    assert int(sess['data']['quantity']) == 10
    assert int(sess['data']['entered']) == 10
    assert sess['data'].get('active_entry_order') is None
    assert len(placed_orders) == 1

    trades = logged.get('/api/records/trade').json()
    assert len(trades) == 2
    total_qty = sum(t['quantity'] for t in trades)
    assert total_qty == 10


def test_broker_rejection_moves_to_entry_paused_without_retry(logged, database, users, monkeypatch):
    """When Zerodha rejects an order, session moves to ENTRY_PAUSED and does not retry."""
    _setup_live_env(logged, database, users, monkeypatch)

    placed_orders = []

    class MockKite:
        def place_order(self, live_confirmed=False, **kwargs):
            placed_orders.append(kwargs)
            return {'order_id': 'ZRD_REJECT_01'}

        def order_history(self, order_id):
            return [{
                'status': 'REJECTED',
                'filled_quantity': 0,
                'quantity': 10,
                'average_price': 0,
                'status_message': 'RMS:Margin Insufficient',
            }]

    mock_kite = MockKite()
    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (mock_kite, True))
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': 1300.0,
            'tradingsymbol': 'RELIANCE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    r = logged.post('/api/strategies', json=_live_cfg())
    s = logged.post(f"/api/strategies/{r.json()['id']}/sessions", headers={'idempotency-key': 'reject-test-0001'})

    # Cycle 1: Order is placed and rejected
    run_once()
    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'ENTRY_PAUSED'
    assert sess['data']['entry_cancelled'] is True
    assert sess['data']['protective_action'] == 'RMS:Margin Insufficient'
    assert sess['data'].get('active_entry_order') is None

    # Cycle 2: Must NOT retry order placement
    run_once()
    assert len(placed_orders) == 1
    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'ENTRY_PAUSED'


def test_network_timeout_reconciled_by_tag_prevents_duplicate_orders(logged, database, users, monkeypatch):
    """When place_order throws a transport error, pre/post reconciliation by tag recovers order."""
    _setup_live_env(logged, database, users, monkeypatch)

    place_attempts = 0
    orders_book = []

    class MockKite:
        def place_order(self, live_confirmed=False, **kwargs):
            nonlocal place_attempts
            place_attempts += 1
            # Simulate: Zerodha accepted order and tagged it, but network dropped before response reached client
            orders_book.append({
                'order_id': 'ZRD_TIMEOUT_RECOVERED_01',
                'tag': kwargs.get('tag'),
                'status': 'COMPLETE',
                'filled_quantity': 10,
                'quantity': 10,
                'average_price': '1305.00',
            })
            raise BrokerTransportAmbiguous('Read timed out from Zerodha API')

        def orders(self):
            return orders_book

        def order_history(self, order_id):
            return [o for o in orders_book if o['order_id'] == order_id]

    mock_kite = MockKite()
    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (mock_kite, True))
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': 1305.00,
            'tradingsymbol': 'RELIANCE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    r = logged.post('/api/strategies', json=_live_cfg())
    s = logged.post(f"/api/strategies/{r.json()['id']}/sessions", headers={'idempotency-key': 'timeout-recon-0001'})

    # Worker executes: place_order raises timeout, but catch block queries orders() by tag and recovers!
    run_once()

    assert place_attempts == 1
    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'ACTIVE'
    assert int(sess['data']['quantity']) == 10
    assert sess['data']['broker_order_id'] == 'ZRD_TIMEOUT_RECOVERED_01'

    # In next cycle, it does not call place_order again
    run_once()
    assert place_attempts == 1


def test_crash_recovery_resumes_in_flight_order_from_db(logged, database, users, monkeypatch):
    """If worker process restarts while an order was in-flight, it resumes without duplicate order."""
    _setup_live_env(logged, database, users, monkeypatch)

    placed_orders = []

    class MockKite:
        def place_order(self, live_confirmed=False, **kwargs):
            placed_orders.append(kwargs)
            return {'order_id': 'ZRD_CRASH_01'}

        def order_history(self, order_id):
            return [{
                'status': 'COMPLETE',
                'filled_quantity': 10,
                'quantity': 10,
                'average_price': '1300',
            }]

    mock_kite = MockKite()
    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (mock_kite, True))
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': 1300.0,
            'tradingsymbol': 'RELIANCE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    r = logged.post('/api/strategies', json=_live_cfg())
    s = logged.post(f"/api/strategies/{r.json()['id']}/sessions", headers={'idempotency-key': 'crash-restart-0001'})
    sid = s.json()['id']

    # Simulate: order was placed in prior process run, saved in DB, then process restarted
    with database.begin() as db:
        sess_obj = db.get(TradingSession, sid)
        d = json.loads(sess_obj.data)
        d['active_entry_order'] = {
            'order_id': 'ZRD_CRASH_01',
            'tag': f"{sid.replace('-', '')[:15]}E",
            'filled_quantity': 0,
            'requested_quantity': 10,
            'placed_at': datetime.now(timezone.utc).isoformat(),
        }
        sess_obj.data = json.dumps(d)

    # Worker starts up with run_once(recover=False)
    run_once()

    # Must NOT call place_order again because active_entry_order is in DB!
    assert len(placed_orders) == 0

    sess = logged.get('/api/sessions').json()[0]
    assert int(sess['data']['quantity']) == 10
    assert sess['data']['broker_order_id'] == 'ZRD_CRASH_01'
    assert sess['data'].get('active_entry_order') is None


def test_paper_trading_unaffected_by_live_logic(logged, monkeypatch):
    """Verify paper trading executes instantly without mock broker calls and records PROFIT correctly."""
    prices = {'RELIANCE': 1300.0}

    import app.worker as worker_mod
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': prices['RELIANCE'],
            'tradingsymbol': 'RELIANCE',
            'source': 'MOCK_FEED',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    r = logged.post('/api/strategies', json=_live_cfg(name='Paper Test', mode='paper', confirm_live=False, target='50', max_loss='40', per_trade_loss='40'))
    assert r.status_code == 201
    s = logged.post(f"/api/strategies/{r.json()['id']}/sessions", headers={'idempotency-key': 'paper-clean-0001'})
    assert s.status_code == 201
    sid = s.json()['id']

    # Entry cycle: enters immediately at 1300
    run_once()
    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'ACTIVE'
    assert int(sess['data']['quantity']) == 10

    # Price moves to 1306 (+60 >= target 50)
    prices['RELIANCE'] = 1306.0
    run_once()

    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'COMPLETED'
    assert sess['data']['outcome'] == 'PROFIT'
    assert int(sess['data']['quantity']) == 0
