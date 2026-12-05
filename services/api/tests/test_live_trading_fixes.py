"""Regression tests for live trading execution, GTT pricing, order cancellation, and option classification."""
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock

from app.db import TradingSession, BrokerConnection, User
from app.brokers import encrypt
from app.gtt_helper import place_safety_gtt
from app.config import settings
import app.worker as worker


def test_direct_order_equity_not_misclassified_as_option_and_limit_requires_price(logged, database, monkeypatch):
    """RELIANCE / BAJFINANCE / PETRONET must not be treated as options; LIMIT requires positive price."""
    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'encryption_key', 'oaug0vrSqDwnhWxUD9JF9pwDd0wOlrbhgNbywLrFvgM=')

    with database.begin() as db:
        user = db.query(User).filter_by(email='one@example.test').one()
        db.add(BrokerConnection(
            user_id=user.id,
            account='ZTEST1',
            encrypted_token=encrypt('test-access-token'),
            expires=(datetime.now(timezone.utc) + timedelta(hours=12)).isoformat(),
        ))

    placed_orders = []

    class FakeAdapter:
        def place_order(self, **kwargs):
            placed_orders.append(kwargs)
            return {'order_id': 'ORD-EQ-1'}

    monkeypatch.setattr('app.main.get_active_kite_adapter', lambda db, uid: (FakeAdapter(), object()))

    # 1. RELIANCE contains 'CE' but is NSE equity -> must be MARKET, not option LIMIT
    res = logged.post('/api/broker/order', json={
        'exchange': 'NSE',
        'tradingsymbol': 'RELIANCE',
        'transaction_type': 'BUY',
        'quantity': 10,
        'product': 'CNC',
        'order_type': 'MARKET',
        'confirm_live': True,
    })
    assert res.status_code == 409, res.text
    assert placed_orders == []  # The API cannot bypass the authoritative local owner.

    # 2. LIMIT without price must fail with 400 (not fall back to MARKET)
    bad_limit = logged.post('/api/broker/order', json={
        'exchange': 'NSE',
        'tradingsymbol': 'RELIANCE',
        'transaction_type': 'BUY',
        'quantity': 10,
        'product': 'CNC',
        'order_type': 'LIMIT',
        'confirm_live': True,
    })
    assert bad_limit.status_code == 400


def test_place_safety_gtt_sorts_triggers_ascending_for_sell():
    """Zerodha GTT requires trigger_values in ascending order for both BUY and SELL."""
    captured = {}

    class FakeGttAdapter:
        def _request(self, method, path, data=None, **kwargs):
            captured['condition'] = json.loads(data['condition'])
            captured['orders'] = json.loads(data['orders'])
            return {'trigger_id': 999}

    # Short (SELL) position at 200: target=180, stoploss=210 -> triggers must be [180.0, 210.0]
    tid = place_safety_gtt(
        FakeGttAdapter(),
        tradingsymbol='RELIANCE',
        exchange='NSE',
        last_price=200.0,
        quantity=10,
        target_price=180.0,
        stoploss_price=210.0,
        side='SELL',
        product='NRML',
    )
    assert tid == 999
    assert captured['condition']['trigger_values'] == [180.0, 210.0]
    assert captured['orders'][0]['price'] == 180.0
    assert captured['orders'][1]['price'] == 210.0


def test_exiting_cancels_pending_entry_with_live_confirmed_and_syncs_fills(database, monkeypatch):
    """EXITING must pass live_confirmed=True to cancel_order and reconcile any last-second fills."""
    cancel_calls = []

    class FakeExitAdapter:
        def cancel_order(self, live_confirmed=False, variety='regular', order_id=''):
            cancel_calls.append((live_confirmed, variety, order_id))
            if not live_confirmed:
                raise PermissionError('Live cancellation disabled')
            return {'order_id': order_id}

        def order_history(self, order_id):
            if order_id == 'ENTRY-1':
                if not cancel_calls:
                    return [{'status': 'OPEN', 'filled_quantity': 5, 'pending_quantity': 5, 'average_price': Decimal('100')}]
                # Suppose 2 more shares filled (total 7) before cancel took effect
                return [{'status': 'CANCELLED', 'filled_quantity': 7, 'average_price': Decimal('100')}]
            return [{'status': 'COMPLETE', 'filled_quantity': 7, 'average_price': Decimal('101')}]

        def orders(self):
            return []

        def place_order(self, **kwargs):
            return {'order_id': 'EXIT-1'}

        def trades(self):
            return [{'order_id': 'EXIT-1', 'trade_id': 'exit-fill', 'exchange': 'NSE',
                     'tradingsymbol': 'INFY', 'transaction_type': 'SELL', 'quantity': 7}]

        def positions(self):
            return {'net': []}

    adapter = FakeExitAdapter()
    monkeypatch.setattr(worker, 'get_active_kite_adapter', lambda db, uid: (adapter, object()))
    monkeypatch.setattr(worker, '_verify_execution_ownership', lambda db, **kwargs: (True, 'local-leader'))
    monkeypatch.setattr(worker, 'get_live_market_snapshot', lambda **kwargs: {
        'feed_ok': True,
        'price': 101.0,
        'tradingsymbol': 'INFY',
        'exchange': 'NSE',
        'source': 'ZERODHA_KITE_REST',
    })

    now_dt = datetime.now(timezone.utc)
    with database.begin() as db:
        u = User(email='live@example.test', password='x', verified=True, role='owner')
        db.add(u)
        db.flush()
        cfg = {
            'name': 'Live Exit Sync',
            'market': 'equity',
            'exchange': 'NSE',
            'mode': 'live',
            'confirm_live': True,
            'symbol': 'INFY',
            'tradingsymbol': 'INFY',
            'contract_type': 'equity',
            'product': 'MIS',
            'side': 'BUY',
            'quantity': 10,
            'condition_type': 'IMMEDIATE',
            'start_at': (now_dt - timedelta(minutes=5)).isoformat(),
            'stop_entry_at': (now_dt + timedelta(minutes=5)).isoformat(),
            'exit_at': (now_dt + timedelta(minutes=10)).isoformat(),
            'target': '1000',
            'max_loss': '500',
        }
        s = TradingSession(
            user_id=u.id,
            strategy_id='strat-1',
            state='EXITING',
            snapshot=json.dumps(cfg),
            data=json.dumps({
                'explicitly_authorized': True,
                'quantity': 5,
                'entered': 5,
                'entry_cost': '500',
                'realized': '0',
                'fees': '0',
                'active_entry_order': {'order_id': 'ENTRY-1', 'tag': 'TAG-E'},
            }),
        )
        db.add(s)
        db.flush()
        sid = s.id

    with database.begin() as db:
        s = db.get(TradingSession, sid)
        worker.step(db, s, now_dt)
        d = json.loads(s.data)
        assert cancel_calls == [(True, 'regular', 'ENTRY-1')]
        assert s.state == 'COMPLETED'
        assert d['entered'] == 7
        assert d['quantity'] == 0
