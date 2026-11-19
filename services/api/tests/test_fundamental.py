import json
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
import pytest

from app.db import TradingSession, Strategy, Record
from app.domain import account_daily_pnl, evaluate_fundamental_filters, check_daily_lockout
from app.fundamental import (
    get_fundamental_plan, get_daily_lockout, set_daily_lockout,
    calculate_user_daily_pnl, get_ist_now, IST
)
from app.schemas import StrategyInput, Candle
import app.worker as worker

SAMPLE_STRATEGY = {
    'name': 'Fundamental Test Strategy',
    'mode': 'paper',
    'symbol': 'SYNTHETIC-OPTION',
    'side': 'BUY',
    'quantity': 10,
    'fill_quantity': 5,
    'start_at': '2026-11-11T09:15:00+05:30',
    'stop_entry_at': '2026-11-11T15:00:00+05:30',
    'exit_at': '2026-11-11T15:30:00+05:30',
    'timezone': 'Asia/Kolkata',
    'target': '500',
    'max_loss': '500',
    'max_position_value': '10000',
    'per_trade_loss': '250',
    'fees_per_fill': '10',
    'slippage': '0.05',
    'latency_ticks': 0,
    'entry_rule': {
        'version': 1,
        'field': 'synthetic_price',
        'operator': 'gte',
        'threshold': '100',
        'timeframe': 'tick',
        'max_age_seconds': 10
    }
}


def test_plan_validation_and_isolation(logged):
    plan = logged.get('/api/fundamental').json()['config']
    assert logged.post('/api/fundamental', json={**plan, 'close_time': '08:00'}).status_code == 422
    assert logged.post('/api/fundamental', json={**plan, 'daily_loss': '-10'}).status_code == 422
    assert logged.post('/api/fundamental', json={**plan, 'daily_target': '5000'}).status_code == 200
    res = logged.get('/api/fundamental').json()
    assert res['config']['daily_target'] == '5000.00' or res['config']['daily_target'] == '5000'
    assert res['automatic_enforcement'] is False
    assert res['active'] is False

    # Isolation across users
    logged.post('/api/auth/logout')
    r = logged.post('/api/auth/login', json={'email': 'two@example.test', 'password': 'Correct-password-2'})
    logged.headers['x-csrf-token'] = r.json()['csrf']
    assert logged.get('/api/fundamental').json()['saved'] is False


def test_toggle_and_activation_status(logged):
    # Initial status is inactive
    r = logged.get('/api/fundamental').json()
    assert r['active'] is False
    assert r['status'] == 'INACTIVE'

    # Toggle active
    toggle_res = logged.post('/api/fundamental/toggle').json()
    assert toggle_res['active'] is True

    # Now status reflects active session window
    r2 = logged.get('/api/fundamental').json()
    assert r2['active'] is True
    assert r2['automatic_enforcement'] is True
    assert r2['status'] in {'ACTIVE', 'PRE_OPEN', 'SQUARE_OFF'}

    # Save with active=True explicitly
    plan = r2['config']
    save_res = logged.post('/api/fundamental', json={**plan, 'active': True, 'daily_target': '2500'}).json()
    assert save_res['active'] is True
    assert logged.get('/api/fundamental').json()['config']['daily_target'] in {'2500', '2500.00'}


def test_daily_account_pnl_calculation():
    # Realized + Unrealized - Fees = Net
    sessions_data = [
        {'realized': '1500.50', 'unrealized': '200.00', 'fees': '50.25', 'quantity': 5},
        {'realized': '-300.00', 'unrealized': '0.00', 'fees': '20.00', 'quantity': 0},
    ]
    pnl = account_daily_pnl(sessions_data)
    assert pnl['realized'] == Decimal('1200.50')
    assert pnl['unrealized'] == Decimal('200.00')
    assert pnl['fees'] == Decimal('70.25')
    assert pnl['net'] == Decimal('1330.25')


def test_daily_target_lockout_and_exit_in_worker(logged, database, users, monkeypatch):
    # Set Fundamental active with daily target 1000
    plan = {
        'active': True,
        'open_time': '00:00',
        'close_time': '23:59',
        'daily_target': '1000',
        'daily_loss': '1000',
        'volume_enabled': False,
        'minimum_volume': 100000,
        'ma_enabled': False,
        'ma_period': 10
    }
    logged.post('/api/fundamental', json=plan)

    today_ist = get_ist_now().strftime('%Y-%m-%d')
    with database.begin() as db:
        # Create a session whose gain causes daily net to hit target
        s = TradingSession(
            user_id=users[0],
            strategy_id='strat-1',
            state='ACTIVE',
            snapshot=json.dumps(SAMPLE_STRATEGY),
            data=json.dumps({
                'tick': 10,
                'quantity': 10,
                'entered': 10,
                'entry_cost': '1000',
                'realized': '1200',
                'unrealized': '0',
                'fees': '50',
                'estimated_net': '1150',
                'entry_cancelled': False
            })
        )
        db.add(s)

    # Run worker step
    worker.run_once()

    with database() as db:
        sess = db.get(TradingSession, s.id)
        data = json.loads(sess.data)
        assert data['entry_cancelled'] is True
        assert data['protective_action'] == 'DAILY_TARGET_REACHED'
        # State should be moved to EXITING or RECONCILING
        assert sess.state in {'EXITING', 'RECONCILING', 'COMPLETED'}

        # Verify lockout record is created and persists
        lockout = get_daily_lockout(db, users[0], today_ist)
        assert lockout is not None
        assert lockout['reason'] == 'DAILY_TARGET_REACHED'

    # Verify new session creation is blocked due to lockout
    now = datetime.now(timezone.utc)
    strat_payload = {
        **SAMPLE_STRATEGY,
        'start_at': (now - timedelta(minutes=5)).isoformat(),
        'stop_entry_at': (now + timedelta(minutes=10)).isoformat(),
        'exit_at': (now + timedelta(minutes=30)).isoformat(),
    }
    strat_res = logged.post('/api/strategies', json=strat_payload)
    assert strat_res.status_code == 201
    strat_id = strat_res.json()['id']
    attempt = logged.post(f'/api/strategies/{strat_id}/sessions', headers={'Idempotency-Key': 'a'*32})
    assert attempt.status_code == 422
    assert 'Daily lockout active' in attempt.json()['detail']


def test_daily_loss_limit_lockout_and_exit_in_worker(logged, database, users):
    plan = {
        'active': True,
        'open_time': '00:00',
        'close_time': '23:59',
        'daily_target': '5000',
        'daily_loss': '800',
        'volume_enabled': False,
        'minimum_volume': 100000,
        'ma_enabled': False,
        'ma_period': 10
    }
    logged.post('/api/fundamental', json=plan)
    today_ist = get_ist_now().strftime('%Y-%m-%d')

    with database.begin() as db:
        s = TradingSession(
            user_id=users[0],
            strategy_id='strat-2',
            state='ACTIVE',
            snapshot=json.dumps(SAMPLE_STRATEGY),
            data=json.dumps({
                'tick': 10,
                'quantity': 10,
                'entered': 10,
                'entry_cost': '1000',
                'realized': '-900',
                'unrealized': '0',
                'fees': '50',
                'estimated_net': '-950',
                'entry_cancelled': False
            })
        )
        db.add(s)

    worker.run_once()

    with database() as db:
        sess = db.get(TradingSession, s.id)
        data = json.loads(sess.data)
        assert data['entry_cancelled'] is True
        assert data['protective_action'] == 'DAILY_LOSS_LIMIT_REACHED'
        lockout = get_daily_lockout(db, users[0], today_ist)
        assert lockout is not None
        assert lockout['reason'] == 'DAILY_LOSS_LIMIT_REACHED'


def test_lockout_persists_across_worker_restarts(database, users):
    today_ist = get_ist_now().strftime('%Y-%m-%d')
    with database.begin() as db:
        set_daily_lockout(db, users[0], today_ist, 'DAILY_TARGET_REACHED', Decimal('1500'), Decimal('1000'), Decimal('1000'))
        s = TradingSession(
            user_id=users[0],
            strategy_id='strat-3',
            state='SCHEDULED',
            snapshot=json.dumps(SAMPLE_STRATEGY),
            data=json.dumps({'entry_cancelled': False})
        )
        db.add(s)

    # Worker starts up afresh with recover=True
    worker.run_once(recover=True)

    with database() as db:
        sess = db.get(TradingSession, s.id)
        # Lockout forced the scheduled session to STOPPED
        assert sess.state == 'STOPPED'
        data = json.loads(sess.data)
        assert data['entry_cancelled'] is True
        assert data['protective_action'] == 'DAILY_TARGET_REACHED'


def test_ist_day_rollover(database, users):
    yesterday = '2026-11-10'
    today = '2026-11-11'

    # Lockout recorded yesterday
    with database.begin() as db:
        set_daily_lockout(db, users[0], yesterday, 'DAILY_TARGET_REACHED', Decimal('1200'), Decimal('1000'), Decimal('1000'))

    with database() as db:
        # Lockout is present for yesterday
        assert get_daily_lockout(db, users[0], yesterday) is not None
        # On today's date, lockout is NOT active
        assert get_daily_lockout(db, users[0], today) is None


def test_square_off_time_enforcement(database, users, monkeypatch):
    plan = {
        'active': True,
        'open_time': '09:00',
        'close_time': '15:15',
        'daily_target': '5000',
        'daily_loss': '5000'
    }
    with database.begin() as db:
        db.add(Record(user_id=users[0], kind='fundamental', payload=json.dumps(plan)))
        s = TradingSession(
            user_id=users[0],
            strategy_id='strat-4',
            state='ACTIVE',
            snapshot=json.dumps(SAMPLE_STRATEGY),
            data=json.dumps({'tick': 5, 'quantity': 10, 'entered': 10, 'entry_cost': '1000', 'realized': '0', 'unrealized': '0', 'fees': '0', 'entry_cancelled': False})
        )
        db.add(s)

    # Simulate clock at 15:30 IST (square-off time is 15:15 IST)
    mock_clock = datetime(2026, 11, 11, 15, 30, tzinfo=IST).astimezone(timezone.utc)
    monkeypatch.setattr('app.worker.get_ist_now', lambda c=None: mock_clock.astimezone(IST))

    worker.run_once()

    with database() as db:
        sess = db.get(TradingSession, s.id)
        data = json.loads(sess.data)
        assert data['entry_cancelled'] is True
        assert data['protective_action'] == 'SQUARE_OFF'
        assert sess.state in {'EXITING', 'RECONCILING', 'COMPLETED'}


def test_reconciliation_zero_residual_quantity(database, users):
    # Verify positions are never claimed complete until residual quantity is 0
    with database.begin() as db:
        s = TradingSession(
            user_id=users[0],
            strategy_id='strat-5',
            state='EXITING',
            snapshot=json.dumps({**SAMPLE_STRATEGY, 'quantity': 10, 'fill_quantity': 5}),
            data=json.dumps({
                'tick': 10,
                'quantity': 10,
                'entered': 10,
                'entry_cost': '1000',
                'realized': '0',
                'fees': '0',
                'price': '100',
                'last_tick': datetime.now(timezone.utc).isoformat(),
                'emergency': True
            })
        )
        db.add(s)

    clock = datetime.now(timezone.utc)
    # Pass 1: partial exit fills 5 of 10. Residual quantity is 5.
    with database.begin() as db:
        sess = db.get(TradingSession, s.id)
        worker.step(db, sess, clock)

    with database() as db:
        sess = db.get(TradingSession, s.id)
        data = json.loads(sess.data)
        assert data['quantity'] == 5
        # Must NOT be completed because residual quantity > 0!
        assert sess.state == 'EXITING' or sess.state == 'RECONCILING'
        assert sess.state != 'COMPLETED'

    # Pass 2: fills remaining 5. Residual quantity becomes 0.
    with database.begin() as db:
        sess = db.get(TradingSession, s.id)
        worker.step(db, sess, clock)

    with database() as db:
        sess = db.get(TradingSession, s.id)
        data = json.loads(sess.data)
        assert data['quantity'] == 0
        # Now confirmed COMPLETED with 0 residual quantity!
        assert sess.state == 'COMPLETED'


def test_fundamental_candle_filters_volume_and_ma():
    # 1. Missing candle data when filter enabled
    ok, err = evaluate_fundamental_filters(True, 100000, False, 10, [], Decimal('105'))
    assert ok is False
    assert err == 'MISSING_CANDLE_DATA'

    # 2. Volume filter
    candles = [
        {'time': '2026-11-11T09:15:00+05:30', 'open': '100', 'high': '105', 'low': '99', 'close': '104', 'volume': 50000},
        {'time': '2026-11-11T09:20:00+05:30', 'open': '104', 'high': '108', 'low': '103', 'close': '107', 'volume': 80000},
    ]
    ok, err = evaluate_fundamental_filters(True, 100000, False, 10, candles, Decimal('107'))
    assert ok is False
    assert 'VOLUME_BELOW_THRESHOLD' in err

    # Volume passes
    candles.append({'time': '2026-11-11T09:25:00+05:30', 'open': '107', 'high': '110', 'low': '106', 'close': '109', 'volume': 150000})
    ok, err = evaluate_fundamental_filters(True, 100000, False, 10, candles, Decimal('109'))
    assert ok is True
    assert err is None

    # 3. Moving Average filter (period=3)
    # closes: 104, 107, 109. SMA = (104 + 107 + 109) / 3 = 106.6666...
    # Price 105 <= SMA -> fail
    ok, err = evaluate_fundamental_filters(False, 1000, True, 3, candles, Decimal('105'))
    assert ok is False
    assert 'PRICE_BELOW_OR_EQUAL_MA' in err

    # Price 108 > SMA -> pass
    ok, err = evaluate_fundamental_filters(False, 1000, True, 3, candles, Decimal('108'))
    assert ok is True
    assert err is None

    # Insufficient candles for MA period
    ok, err = evaluate_fundamental_filters(False, 1000, True, 10, candles, Decimal('108'))
    assert ok is False
    assert 'INSUFFICIENT_CANDLES_FOR_MA' in err


def test_cross_account_isolation_and_exit_all(logged, database, users):
    # Set lockout for user 0
    today_ist = get_ist_now().strftime('%Y-%m-%d')
    with database.begin() as db:
        set_daily_lockout(db, users[0], today_ist, 'DAILY_TARGET_REACHED', Decimal('2000'), Decimal('1000'), Decimal('1000'))
        a = TradingSession(user_id=users[0], strategy_id='test', state='ACTIVE', snapshot='{}', data=json.dumps({'quantity': 5}))
        b = TradingSession(user_id=users[1], strategy_id='test', state='ACTIVE', snapshot='{}', data=json.dumps({'quantity': 5}))
        c = TradingSession(user_id=users[0], strategy_id='test', state='COMPLETED', snapshot='{}', data=json.dumps({'quantity': 0}))
        db.add_all([a, b, c])
        db.flush()
        ids = [a.id, b.id, c.id]

    with database() as db:
        # User 0 is locked out
        assert get_daily_lockout(db, users[0], today_ist) is not None
        # User 1 is NOT locked out
        assert get_daily_lockout(db, users[1], today_ist) is None

    # exit-all is strictly scoped to logged user (users[0])
    response = logged.post('/api/fundamental/exit-all')
    assert response.status_code == 200
    assert response.json()['requested'] == 1

    with database() as db:
        # User 0 active session has emergency flag
        assert json.loads(db.get(TradingSession, ids[0]).data)['emergency'] is True
        # User 1 active session was untouched!
        assert 'emergency' not in json.loads(db.get(TradingSession, ids[1]).data)
        # User 0 completed session was untouched!
        assert 'emergency' not in json.loads(db.get(TradingSession, ids[2]).data)
