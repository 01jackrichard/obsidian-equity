"""Comprehensive End-to-End Mocked Integration Test for Portable Local Execution Agent.
Verifies the complete flow without real broker orders:
Website creates strategy -> FastAPI validates -> PostgreSQL stores session ->
Local agent receives session -> Entry condition met -> Mock Zerodha returns order ID ->
Partial fill -> Remaining fill complete -> Position monitoring -> Stop-loss triggers ->
Mock exit order submitted -> Exit partial fill -> Remaining exit complete ->
Broker reconciliation confirms zero position -> Dashboard displays COMPLETED.
Also verifies disconnected agent, restart, and ambiguous broker submission recovery.
"""
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import select

_AGENT_ROOT = str(Path(__file__).resolve().parents[2] / 'local-execution-agent')
if _AGENT_ROOT not in sys.path:
    sys.path.insert(0, _AGENT_ROOT)

from app.db import TradingSession, Record, User, BrokerConnection, Strategy
from app.auth import hasher, issue_token
from app.worker import run_once
from app.market_feed import set_websocket_feed
from app.brokers import KiteAdapter, BrokerTransportAmbiguous, BrokerError
from agent.recovery import BrokerReconciliationEngine


class OrdersCollection(dict):
    def __call__(self):
        return list(self.values())


class MockKiteAdapter:
    """Deterministic Mock of Zerodha Kite Connect API."""

    def __init__(self):
        self.orders = OrdersCollection()
        self.gtt_triggers = {}
        self._positions = []
        self.call_log = []

    @property
    def positions(self):
        class _PosWrapper(list):
            def __call__(self):
                return {'net': list(self), 'day': []}
        return _PosWrapper(self._positions)

    @positions.setter
    def positions(self, val):
        if isinstance(val, dict):
            self._positions = val.get('net', [])
        else:
            self._positions = list(val)

    def quote(self, instruments):
        self.call_log.append(('quote', instruments))
        res = {}
        for inst in instruments:
            res[inst] = {
                'last_price': 2505.0,
                'ohlc': {'close': 2500.0},
                'volume': 150000,
                'oi': 12000,
            }
        return res

    def place_order(self, variety='regular', exchange=None, tradingsymbol=None, transaction_type=None, quantity=0, order_type='MARKET', product='MIS', price=None, trigger_price=None, tag=None, live_confirmed=False, **kwargs):
        oid = f"mock-order-{len(self.orders) + 1}"
        self.orders[oid] = {
            'order_id': oid,
            'variety': variety,
            'exchange': exchange,
            'tradingsymbol': tradingsymbol,
            'transaction_type': transaction_type,
            'quantity': quantity,
            'filled_quantity': 0,
            'status': 'OPEN',
            'average_price': price or 2500.0,
            'tag': tag,
            'order_timestamp': datetime.now(timezone.utc).isoformat(),
        }
        self.call_log.append(('place_order', oid, transaction_type, quantity))
        return {'order_id': oid}

    def get_order_status(self, order_id):
        return self.orders.get(str(order_id), {'status': 'UNKNOWN'})

    def get_order_history(self, order_id):
        o = self.orders.get(str(order_id), {})
        return [{
            'order_id': str(order_id),
            'status': o.get('status', 'OPEN'),
            'filled_quantity': o.get('filled_quantity', 0),
            'pending_quantity': int(o.get('quantity', 0)) - int(o.get('filled_quantity', 0)),
            'quantity': o.get('quantity', 0),
            'average_price': o.get('average_price', 0.0),
            'order_timestamp': o.get('order_timestamp'),
        }]

    def order_history(self, order_id):
        return self.get_order_history(order_id)

    def trades(self):
        return [{**order, 'trade_id': 'fill-' + oid, 'quantity': order['filled_quantity']}
                for oid, order in self.orders.items() if order['filled_quantity'] > 0]

    def cancel_order(self, variety='regular', order_id=''):
        if str(order_id) in self.orders:
            self.orders[str(order_id)]['status'] = 'CANCELLED'
            return True
        return False

    def _request(self, method, endpoint, data=None, params=None, **kwargs):
        self.call_log.append(('_request', method, endpoint))
        if endpoint == '/gtt/triggers' and method == 'POST':
            tid = len(self.gtt_triggers) + 9001
            self.gtt_triggers[tid] = data
            return {'trigger_id': tid}
        elif endpoint.startswith('/gtt/triggers/') and method == 'DELETE':
            tid = int(endpoint.split('/')[-1])
            self.gtt_triggers.pop(tid, None)
            return {'trigger_id': tid}
        elif endpoint.startswith('/gtt/triggers/') and method == 'GET':
            tid = int(endpoint.split('/')[-1])
            return {'status': 'active' if tid in self.gtt_triggers else 'deleted'}
        return {}

    def get_positions(self):
        return {'net': self._positions, 'day': []}


class MockWebSocketFeed:
    """Mock KiteTicker WebSocket Feed."""
    def __init__(self):
        self.ticks = {}
        self.is_connected = True

    def get_ltp(self, token, max_age_seconds=5.0):
        return self.ticks.get(token)

    def subscribe(self, tokens):
        pass


def test_full_e2e_local_execution_lifecycle(logged, client, database, monkeypatch):
    """Executes the complete end-to-end lifecycle simulation."""
    # 1. Setup Mock Broker & Active User
    mock_kite = MockKiteAdapter()
    mock_ws = MockWebSocketFeed()
    mock_ws.ticks[256265] = 2505.0  # Fresh streaming tick
    set_websocket_feed(mock_ws)

    # Monkeypatch get_active_kite_adapter in worker, market_feed, and main
    monkeypatch.setattr('app.worker.get_active_kite_adapter', lambda db, uid: (mock_kite, 'MOCK_USER'))
    monkeypatch.setattr('app.market_feed.get_active_kite_adapter', lambda db, uid: (mock_kite, 'MOCK_USER'))
    monkeypatch.setattr('app.main.get_active_kite_adapter', lambda db, uid: (mock_kite, 'MOCK_USER'))
    monkeypatch.setattr('app.worker.live_entry_denial', lambda *args, **kwargs: None)
    monkeypatch.setattr('app.live_policy.live_entry_denial', lambda *args, **kwargs: None)
    monkeypatch.setattr('app.market_feed._load_kite_instruments', lambda adapter, exch: [
        {'tradingsymbol': 'RELIANCE', 'instrument_token': 256265, 'lot_size': 1, 'tick_size': '0.05', 'expiry': None, 'name': 'RELIANCE', 'instrument_type': 'EQ'}
    ])

    # 2. Local Agent Registration & Pairing
    res_pair = logged.post('/api/agent/pairing-token')
    assert res_pair.status_code == 200
    pairing_token = res_pair.json()['pairing_token']

    device_id = "local-windows-node-01"
    res_reg = client.post('/api/agent/register', json={
        'pairing_token': pairing_token,
        'device_id': device_id,
        'device_name': 'Lenovo-LOQ-Trader',
        'agent_version': '1.0.0',
        'public_ip': '157.51.80.121',
    })
    assert res_reg.status_code == 200
    agent_token = res_reg.json()['agent_token']

    # Activate device on dashboard
    res_act = logged.post(f'/api/agent/devices/{device_id}/activate')
    assert res_act.status_code == 200

    # Acquire 30s exclusive execution lease
    res_lease = client.post('/api/agent/lease/acquire', json={'device_id': device_id}, headers={'X-Agent-Token': agent_token})
    assert res_lease.status_code == 200
    assert res_lease.json()['acquired'] is True

    # Set AGENT_DEVICE_ID in environment so worker.py checks lease fencing
    monkeypatch.setenv('AGENT_DEVICE_ID', device_id)
    monkeypatch.setenv('AGENT_FENCING_TOKEN', str(res_lease.json()['fencing_token']))

    # 3. Website creates Strategy & Launches Session
    t = datetime.now(timezone.utc)
    strat_payload = {
        'name': 'E2E Delivery Strategy',
        'market': 'equity',
        'exchange': 'NSE',
        'symbol': 'RELIANCE',
        'side': 'BUY',
        'quantity': 10,
        'product': 'CNC',
        'target': '50',
        'max_loss': '25',
        'start_at': (t - timedelta(seconds=10)).isoformat(),
        'stop_entry_at': (t + timedelta(minutes=5)).isoformat(),
        'exit_at': (t + timedelta(minutes=15)).isoformat(),
        'entry_rule': {'operator': 'gte', 'threshold': '1000'},
        'condition_type': 'PRICE_GTE',
        'mode': 'live',
        'confirm_live': True,
    }
    res_strat = logged.post('/api/strategies', json=strat_payload)
    assert res_strat.status_code == 201, res_strat.text
    strategy_id = res_strat.json()['id']

    res_sess = logged.post(f'/api/strategies/{strategy_id}/sessions', headers={'idempotency-key': 'e2e-session-000001'})
    assert res_sess.status_code == 201, res_sess.text
    session_id = res_sess.json()['id']

    with database() as db:
        sess = db.get(TradingSession, session_id)
        assert sess.state in {'DRAFT', 'SCHEDULED'}

    # 4. Engine Cycle 1: Session starts (DRAFT -> SCHEDULED)
    run_once(recover=False)

    # Engine Cycle 2: SCHEDULED -> ACTIVE, entry triggers, Mock Zerodha receives order
    run_once(recover=False)

    with database() as db:
        sess = db.get(TradingSession, session_id)
        data = json.loads(sess.data)
        recs = [r.payload for r in db.scalars(select(Record).where(Record.session_id == session_id))]
        assert 'active_entry_order' in data or data.get('entered', 0) > 0, f"state={sess.state}, data={data}, records={recs}"
        entry_oid = data.get('active_entry_order', {}).get('order_id') or data.get('broker_order_id')
        assert entry_oid in mock_kite.orders

    # Simulate Partial Fill on Zerodha (4 of 10 filled)
    mock_kite.orders[entry_oid]['status'] = 'PARTIALLY_FILLED'
    mock_kite.orders[entry_oid]['filled_quantity'] = 4
    mock_kite.orders[entry_oid]['average_price'] = 2505.0

    # 5. Engine Cycle 2: Process partial fill
    run_once(recover=False)

    with database() as db:
        sess = db.get(TradingSession, session_id)
        data = json.loads(sess.data)
        assert data['entered'] == 4
        assert data['quantity'] == 4

    # Simulate Remaining Fill completes on Zerodha (10 of 10 filled)
    mock_kite.orders[entry_oid]['status'] = 'COMPLETE'
    mock_kite.orders[entry_oid]['filled_quantity'] = 10
    mock_kite.orders[entry_oid]['average_price'] = 2505.0
    mock_kite.positions = [{'tradingsymbol': 'RELIANCE', 'quantity': 10, 'buy_price': 2505.0}]

    # 6. Engine Cycle 3: Order completes, enters POSITION_OPEN, deploys safety GTT trigger
    run_once(recover=False)

    with database() as db:
        sess = db.get(TradingSession, session_id)
        data = json.loads(sess.data)
        assert data['entered'] == 10
        assert data['quantity'] == 10
        assert Decimal(data['entry_price']) == Decimal('2505.0')
        # Safety GTT trigger was placed on Zerodha!
        assert data.get('gtt_trigger_id') in mock_kite.gtt_triggers

    # 7. Engine Cycle 4: Price drops, Stop-Loss triggers!
    # Update WebSocket tick to 2470.0 (Unrealized P&L = (2470 - 2505) * 10 = -350, exceeding max_loss 25)
    mock_ws.ticks[256265] = 2470.0

    run_once(recover=False)

    with database() as db:
        sess = db.get(TradingSession, session_id)
        data = json.loads(sess.data)
        # Session transitioned to RECONCILING/EXITING due to MAXIMUM_LOSS
        assert sess.state in {'EXITING', 'STOPPED', 'RECONCILING'}
        assert data.get('protective_action') in {'MAXIMUM_LOSS', 'STOP_LOSS'}
        # Safety GTT was cancelled on broker before exit order
        assert len(mock_kite.gtt_triggers) == 0

    # Locate exit order
    exit_oid = None
    with database() as db:
        sess = db.get(TradingSession, session_id)
        data = json.loads(sess.data)
        active_xo = data.get('active_exit_order')
        if active_xo:
            exit_oid = active_xo['order_id']
        elif data.get('broker_order_id'):
            exit_oid = data.get('broker_order_id')

    assert exit_oid in mock_kite.orders

    # 8. Simulate Exit Partial Fill (6 of 10 filled)
    mock_kite.orders[exit_oid]['status'] = 'PARTIALLY_FILLED'
    mock_kite.orders[exit_oid]['filled_quantity'] = 6
    mock_kite.orders[exit_oid]['average_price'] = 2470.0

    run_once(recover=False)

    # Simulate Remaining Exit Fill completes (10 of 10 filled)
    mock_kite.orders[exit_oid]['status'] = 'COMPLETE'
    mock_kite.orders[exit_oid]['filled_quantity'] = 10
    mock_kite.orders[exit_oid]['average_price'] = 2470.0
    mock_kite.positions = [{'tradingsymbol': 'RELIANCE', 'quantity': 0}]

    # 9. Engine Cycle 5: Finalize exit, calculate realized P&L, transition to COMPLETED
    run_once(recover=False)

    with database() as db:
        sess = db.get(TradingSession, session_id)
        assert sess.state == 'COMPLETED'
        data = json.loads(sess.data)
        assert data['quantity'] == 0
        assert data['outcome'] == 'LOSS'
        assert Decimal(data['realized']) < Decimal('0')

    # 10. Dashboard API Verification
    res_view = logged.get('/api/sessions')
    assert res_view.status_code == 200
    sessions_list = res_view.json()
    sess_view = next(s for s in sessions_list if s['id'] == session_id)
    assert sess_view['state'] == 'COMPLETED'
    assert sess_view['data']['quantity'] == 0
    assert sess_view['data']['outcome'] == 'LOSS'


def test_disconnected_agent_restart_and_ambiguous_order_recovery(logged, client, database, monkeypatch):
    """Simulates an ambiguous broker order submission due to network timeout,
    followed by agent restart and automated recovery reconciliation."""
    mock_kite = MockKiteAdapter()
    monkeypatch.setattr('app.worker.get_active_kite_adapter', lambda db, uid: (mock_kite, 'MOCK_USER'))
    monkeypatch.setattr('app.market_feed.get_active_kite_adapter', lambda db, uid: (mock_kite, 'MOCK_USER'))
    monkeypatch.setattr('app.worker.live_entry_denial', lambda *args, **kwargs: None)

    # 1. Create a session in RECONCILING state with an ambiguous order
    with database.begin() as db:
        user = db.scalar(select(User).where(User.email == 'one@example.test'))
        t = datetime.now(timezone.utc)
        strat = Strategy(user_id=user.id, name='Crash Strategy', config='{}')
        db.add(strat)
        db.flush()
        s = TradingSession(
            user_id=user.id,
            strategy_id=strat.id,
            state='RECONCILING',
            snapshot=json.dumps({
                'name': 'Crash Test',
                'market': 'equity',
                'symbol': 'TATASTEEL',
                'side': 'BUY',
                'quantity': 50,
                'target': '10',
                'max_loss': '5',
                'start_at': (t - timedelta(minutes=1)).isoformat(),
                'stop_entry_at': (t + timedelta(minutes=5)).isoformat(),
                'exit_at': (t + timedelta(minutes=10)).isoformat(),
                'fees_per_fill': '20',
                'mode': 'live',
            }),
            data=json.dumps({
                'quantity': 0,
                'last_order_id': 'hanging-order-99',
                'protective_action': 'BROKER_TRANSPORT_AMBIGUOUS',
            }),
        )
        db.add(s)
        db.flush()
        session_id = s.id

    # Add the hanging order into mock broker as COMPLETE
    mock_kite.orders['hanging-order-99'] = {
        'order_id': 'hanging-order-99',
        'status': 'COMPLETE',
        'filled_quantity': 50,
        'average_price': 150.0,
        'order_timestamp': datetime.now(timezone.utc).isoformat(),
    }

    # 2. Run Startup Reconciliation Engine
    recon_engine = BrokerReconciliationEngine(
        db_session_factory=database,
        kite_adapter_factory=lambda uid: mock_kite,
    )
    report = recon_engine.reconcile_on_startup()
    assert report['scanned_sessions'] >= 1
    assert report['reconciled_orders'] >= 1

    # 3. Verify session was reconciled with Zerodha status
    with database() as db:
        sess = db.get(TradingSession, session_id)
        d = json.loads(sess.data)
        assert d.get('broker_status') == 'COMPLETE'
        assert 'reconciled_at' in d
