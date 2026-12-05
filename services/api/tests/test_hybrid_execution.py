import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from cryptography.fernet import Fernet

from app.config import settings
from app.db import BrokerConnection
from app.worker import run_once


def _real_cfg(**overrides):
    now_t = datetime.now(timezone.utc)
    base = {
        'name': 'Reliance Auto',
        'market': 'equity',
        'exchange': 'NSE',
        'mode': 'paper',
        'confirm_live': False,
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


def test_multiple_concurrent_sessions_and_profit_loss_completion(logged, monkeypatch):
    prices = {'RELIANCE': 1300.0, 'CRUDEOIL': 6000.0}

    def fake_snapshot(market, symbol, interval='5m', expiry=None, strike=None, option_type=None, kite_adapter=None, atr_period=10, st_multiplier=Decimal('3')):
        return {
            'market': market,
            'exchange': 'MCX' if market == 'commodities' else 'NSE',
            'symbol': symbol,
            'tradingsymbol': symbol,
            'interval': interval,
            'price': prices[symbol],
            'prev_close': prices[symbol],
            'pct_change': 0.0,
            'volume': 1000,
            'lot_size': 1,
            'tick_size': '0.05',
            'bars': [],
            'supertrend': [],
            'signal': 'BULLISH',
            'st_direction': 1,
            'supertrend_value': str(prices[symbol] - 10),
            'sma20': str(prices[symbol]),
            'source': 'MOCK_LIVE_FEED',
            'kite_connected': False,
            'feed_ok': True,
        }

    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_live_market_snapshot', fake_snapshot)

    # Launch two simultaneous strategies across different markets
    r1 = logged.post('/api/strategies', json=_real_cfg(name='Reliance Bull', market='equity', exchange='NSE', symbol='RELIANCE', quantity=10, target='50', max_loss='40'))
    assert r1.status_code == 201, r1.text
    s1 = logged.post(f"/api/strategies/{r1.json()['id']}/sessions", headers={'idempotency-key': 'concurrent-req-0001'})
    assert s1.status_code == 201, s1.text

    r2 = logged.post('/api/strategies', json=_real_cfg(name='Crude Bear', market='commodities', exchange='MCX', symbol='CRUDEOIL', side='SELL', quantity=2, target='40', max_loss='30', condition_type='IMMEDIATE'))
    assert r2.status_code == 201, r2.text
    s2 = logged.post(f"/api/strategies/{r2.json()['id']}/sessions", headers={'idempotency-key': 'concurrent-req-0002'})
    assert s2.status_code == 201, s2.text

    # Pass 1: Both enter simultaneously at real prices
    run_once()
    sessions = {x['id']: x for x in logged.get('/api/sessions').json()}
    assert sessions[s1.json()['id']]['state'] == 'ACTIVE'
    assert sessions[s1.json()['id']]['data']['quantity'] == 10
    assert sessions[s2.json()['id']]['state'] == 'ACTIVE'
    assert sessions[s2.json()['id']]['data']['quantity'] == 2

    # Price moves: Reliance rises +6 (+60 profit >= 50 target); Crude rises +20 (-40 loss <= -30 max_loss for SELL)
    prices['RELIANCE'] = 1306.0
    prices['CRUDEOIL'] = 6020.0
    run_once()

    sessions = {x['id']: x for x in logged.get('/api/sessions').json()}
    sess1 = sessions[s1.json()['id']]
    sess2 = sessions[s2.json()['id']]
    assert sess1['state'] == 'COMPLETED'
    assert sess1['data']['outcome'] == 'PROFIT'
    assert Decimal(sess1['data']['estimated_net']) == Decimal('60.0')
    assert sess1['data']['protective_action'] == 'PROFIT_TARGET'

    assert sess2['state'] == 'COMPLETED'
    assert sess2['data']['outcome'] == 'LOSS'
    assert Decimal(sess2['data']['estimated_net']) == Decimal('-40.0')
    assert sess2['data']['protective_action'] == 'MAXIMUM_LOSS'


def test_live_mode_requires_kite_and_executes_orders_when_connected(logged, database, users, monkeypatch, local_execution_owner):
    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'encryption_key', Fernet.generate_key().decode())

    # The server gate rejects a live start before broker access.
    monkeypatch.setattr(settings, 'live_trading_enabled', False)
    blocked_strategy = logged.post('/api/strategies', json=_real_cfg(confirm_live=True, mode='live')).json()['id']
    assert logged.post(f'/api/strategies/{blocked_strategy}/sessions', headers={'idempotency-key':'server-disabled-0001'}).status_code == 403
    monkeypatch.setattr(settings, 'live_trading_enabled', True)

    # Attempting live session without Kite connected returns 409
    r_live = logged.post('/api/strategies', json=_real_cfg(name='Live NIFTY', confirm_live=True, mode='live'))
    assert r_live.status_code == 201
    s_blocked = logged.post(f"/api/strategies/{r_live.json()['id']}/sessions", headers={'idempotency-key': 'live-blocked-0001'})
    assert s_blocked.status_code == 409

    # Save owner Kite credentials via API & add active session in DB
    cfg_res = logged.post('/api/broker/config', json={'api_key': 'kite_test_key', 'api_secret': 'kite_test_sec', 'expected_user': 'AB1234'})
    assert cfg_res.status_code == 200
    b_status = logged.get('/api/broker').json()
    assert b_status['configured'] is True
    assert b_status['expected_user'] == 'AB1234'

    from app.brokers import encrypt
    u1, _ = users
    with database.begin() as db:
        db.add(BrokerConnection(
            user_id=u1,
            account='AB1234',
            encrypted_token=encrypt('access_tok_123'),
            expires=(datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
        ))

    placed_orders = []

    class FakeKite:
        def place_order(self, live_confirmed=False, **kwargs):
            assert live_confirmed is True
            placed_orders.append(kwargs)
            return {'order_id': f'ZRD{len(placed_orders)}'}

        def order_history(self, order_id):
            price = '1300' if len(placed_orders) == 1 else '1310'
            return [{'status': 'COMPLETE', 'average_price': price,
                     'filled_quantity': placed_orders[-1]['quantity'], 'pending_quantity': 0}]

        def trades(self):
            return [{'order_id': 'ZRD2', 'trade_id': 'exit-fill', 'exchange': 'NSE',
                     'tradingsymbol': 'RELIANCE', 'transaction_type': 'SELL', 'quantity': 10}]

        def positions(self):
            return {'net': []}

    import app.worker as worker_mod
    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (FakeKite(), True))
    step_prices = [1300.0, 1310.0]
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': step_prices.pop(0) if step_prices else 1310.0,
            'tradingsymbol': 'RELIANCE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '1290',
            'feed_ok': True,
        },
    )

    s_live = logged.post(f"/api/strategies/{r_live.json()['id']}/sessions", headers={'idempotency-key': 'live-exec-00000001'})
    assert s_live.status_code == 201

    run_once()  # entry order
    assert len(placed_orders) == 1
    assert placed_orders[0]['transaction_type'] == 'BUY'

    monkeypatch.setattr(settings, 'live_trading_enabled', False)
    run_once()  # Protective exits remain available when new live entries are disabled.
    assert len(placed_orders) == 2
    assert placed_orders[1]['transaction_type'] == 'SELL'
    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'COMPLETED'
    assert Decimal(sess['data']['estimated_net']) == Decimal('100')


def test_trailing_stop_loss_locks_profit(logged, monkeypatch):
    r_strat = logged.post('/api/strategies', json=_real_cfg(
        name='Trailing Stop Test',
        target='1000',
        max_loss='500',
        trailing_stop_loss='30',
        quantity=10,
    ))
    assert r_strat.status_code == 201

    import app.worker as worker_mod
    # Prices: 1300 (entry), 1320 (+200 peak profit), 1315 (pullback to +150 -> 50 pullback >= 30 trail -> EXIT)
    prices = [1300.0, 1320.0, 1315.0, 1315.0]
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': prices.pop(0) if prices else 1315.0,
            'tradingsymbol': 'RELIANCE',
            'source': 'PAPER_MOCK',
            'st_direction': 1,
            'supertrend_value': '1280',
            'feed_ok': True,
        },
    )

    s_resp = logged.post(f"/api/strategies/{r_strat.json()['id']}/sessions", headers={'idempotency-key': 'tsl-test-000000001'})
    assert s_resp.status_code == 201

    run_once()  # Entry at 1300
    sess = logged.get('/api/sessions').json()[0]
    assert sess['data']['quantity'] == 10

    run_once()  # Price is 1320 -> net is +200, peak_profit recorded as 200
    sess = logged.get('/api/sessions').json()[0]
    assert Decimal(sess['data']['peak_profit']) == Decimal('200')

    run_once()  # Price is 1315 -> net is +150. Pullback (200 - 150 = 50) >= 30 -> TRAILING_STOP_LOSS triggers!
    run_once()  # Completes exit
    sess = logged.get('/api/sessions').json()[0]
    assert sess['state'] == 'COMPLETED'
    assert sess['data']['protective_action'] == 'TRAILING_STOP_LOSS'
    assert Decimal(sess['data']['realized']) > 0


def test_options_live_order_uses_marketable_limit_to_prevent_broker_rejection(logged, users, database, monkeypatch, local_execution_owner):
    import app.worker as worker_mod
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, 'encryption_key', key)
    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'live_fo_enabled', True)

    u1, _ = users
    cfg_res = logged.post('/api/broker/config', json={'api_key': 'kite_test_key', 'api_secret': 'kite_test_sec', 'expected_user': 'AB1234'})
    assert cfg_res.status_code == 200

    from app.brokers import encrypt
    with database.begin() as db:
        db.add(BrokerConnection(
            user_id=u1,
            account='AB1234',
            encrypted_token=encrypt('access_tok_123'),
            expires=(datetime.now(timezone.utc) + timedelta(hours=6)).isoformat(),
        ))

    r_strat = logged.post('/api/strategies', json=_real_cfg(
        name='Nifty Call Option',
        market='index-options',
        exchange='NFO',
        symbol='NIFTY',
        tradingsymbol='NIFTY24N1424000CE',
        contract_type='call',
        option_type='CE',
        strike='24000',
        mode='live',
        confirm_live=True,
        quantity=25,
        target='1000',
        max_loss='500',
    ))
    assert r_strat.status_code == 201

    placed_orders = []
    class FakeKiteOptions:
        def place_order(self, **kwargs):
            placed_orders.append(kwargs)
            return {'order_id': 'KITE_OPT_1'}

        def order_history(self, order_id):
            return [{'status': 'COMPLETE', 'average_price': '150.0'}]

    monkeypatch.setattr(worker_mod, 'get_active_kite_adapter', lambda db, uid: (FakeKiteOptions(), True))
    monkeypatch.setattr(
        worker_mod,
        'get_live_market_snapshot',
        lambda *a, **k: {
            'price': 150.0,
            'tradingsymbol': 'NIFTY24N1424000CE',
            'source': 'ZERODHA_KITE_LIVE',
            'st_direction': 1,
            'supertrend_value': '140',
            'feed_ok': True,
        },
    )

    s_resp = logged.post(f"/api/strategies/{r_strat.json()['id']}/sessions", headers={'idempotency-key': 'opt-test-000000001'})
    assert s_resp.status_code == 201

    run_once()  # Live option entry
    assert len(placed_orders) == 1
    # Check that option order uses LIMIT with marketable price rather than MARKET
    assert placed_orders[0]['order_type'] == 'LIMIT'
    assert 'price' in placed_orders[0]
    assert Decimal(placed_orders[0]['price']) >= Decimal('150.0')

