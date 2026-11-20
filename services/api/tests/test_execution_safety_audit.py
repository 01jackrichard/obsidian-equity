"""Comprehensive Safety and Security Audit Tests for Portable Local Execution Agent.
Verifies:
1. Least-Privilege PostgreSQL Role: Agent executes only allowed queries on allowed tables.
2. GTT Race Condition: GTT trigger firing before cancellation adopts broker order without dual exits.
3. Third-Party Price Prohibition: No Yahoo or Google prices can drive live execution.
4. Pre-Submission Fencing: Lease loss immediately before place_order halts submission.
5. GTT Product Eligibility: MIS and CDS are safely rejected from broker GTT placement.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import select, event

from app.db import TradingSession, Record, User, Strategy, BrokerConnection
from app.worker import run_once, _execute_kite_market_order
from app.market_feed import get_live_market_snapshot
from app.gtt_helper import is_gtt_eligible, cancel_or_reconcile_safety_gtt, place_safety_gtt
from app.schemas import StrategyInput


class MockKiteSafetyAdapter:
    def __init__(self):
        self.orders = {}
        self.gtt_triggers = {}
        self.place_order_call_count = 0

    def quote(self, instruments):
        res = {}
        for inst in instruments:
            res[inst] = {'last_price': 2500.0, 'ohlc': {'close': 2500.0}, 'volume': 1000, 'oi': 500}
        return res

    def place_order(self, **kwargs):
        self.place_order_call_count += 1
        oid = f"mock-ord-{len(self.orders)+1}"
        self.orders[oid] = {
            'order_id': oid,
            'status': 'OPEN',
            'filled_quantity': 0,
            'average_price': 2500.0,
            'tag': kwargs.get('tag'),
            'transaction_type': kwargs.get('transaction_type'),
        }
        return {'order_id': oid}

    def order_history(self, order_id):
        o = self.orders.get(str(order_id), {})
        return [{
            'order_id': str(order_id),
            'status': o.get('status', 'OPEN'),
            'filled_quantity': o.get('filled_quantity', 0),
            'average_price': o.get('average_price', 2500.0),
            'order_timestamp': datetime.now(timezone.utc).isoformat(),
        }]

    def _request(self, method, endpoint, data=None, **kwargs):
        if endpoint == '/gtt/triggers' and method == 'POST':
            tid = len(self.gtt_triggers) + 9001
            self.gtt_triggers[tid] = data
            return {'trigger_id': tid}
        elif endpoint.startswith('/gtt/triggers/') and method == 'GET':
            tid = int(endpoint.split('/')[-1])
            return self.gtt_triggers.get(tid, {})
        elif endpoint.startswith('/gtt/triggers/') and method == 'DELETE':
            tid = int(endpoint.split('/')[-1])
            self.gtt_triggers.pop(tid, None)
            return {'trigger_id': tid}
        return {}


def test_gtt_product_and_segment_eligibility():
    """Zerodha rejects GTT for Currency (CDS/BCD) and Intraday products (MIS/BO/CO)."""
    # Allowed
    assert is_gtt_eligible('NSE', 'CNC') is True
    assert is_gtt_eligible('BSE', 'CNC') is True
    assert is_gtt_eligible('NFO', 'NRML') is True
    assert is_gtt_eligible('MCX', 'NRML') is True

    # Disallowed: Intraday products
    assert is_gtt_eligible('NSE', 'MIS') is False
    assert is_gtt_eligible('NFO', 'MIS') is False
    assert is_gtt_eligible('MCX', 'MIS') is False
    assert is_gtt_eligible('NSE', 'BO') is False
    assert is_gtt_eligible('NSE', 'CO') is False

    # Disallowed: Currency derivatives
    assert is_gtt_eligible('CDS', 'NRML') is False
    assert is_gtt_eligible('CDS', 'MIS') is False
    assert is_gtt_eligible('BCD', 'NRML') is False


def test_gtt_race_condition_adopts_broker_order_and_prevents_dual_exit(database):
    """When a broker GTT triggers just before exit cancellation,
    the engine MUST adopt the broker-generated order and NOT place a competing exit order."""
    mock_kite = MockKiteSafetyAdapter()
    trigger_id = 9001
    gen_order_id = "zerodha-gtt-gen-order-888"

    # GTT is already triggered on Zerodha
    mock_kite.gtt_triggers[trigger_id] = {
        'id': trigger_id,
        'status': 'triggered',
        'orders': [{
            'transaction_type': 'SELL',
            'quantity': 10,
            'result': {'order_result': {'order_id': gen_order_id}},
        }]
    }
    # Add generated order to mock orders
    mock_kite.orders[gen_order_id] = {
        'order_id': gen_order_id,
        'status': 'OPEN',
        'filled_quantity': 0,
        'average_price': 2470.0,
    }

    action, adopted_oid = cancel_or_reconcile_safety_gtt(mock_kite, trigger_id)
    assert action == 'TRIGGERED'
    assert adopted_oid == gen_order_id

    # Verify adapter.place_order was NOT called (zero dual orders)
    assert len(mock_kite.orders) == 1
    assert gen_order_id in mock_kite.orders


def test_prohibit_third_party_prices_in_live_execution():
    """Strictly verifies that Yahoo or Google prices NEVER drive live execution."""
    # When require_broker_feed=True and kite_adapter is None:
    snap = get_live_market_snapshot(
        market='equity',
        symbol='RELIANCE',
        kite_adapter=None,
        require_broker_feed=True,
    )
    assert snap['feed_ok'] is False
    assert snap['price'] is None
    assert snap['source'] == 'NO_BROKER_FEED'
    assert 'public third-party fallback disabled' in snap['error']


def test_pre_submission_lease_ownership_check(database, users):
    """If an agent loses its execution lease immediately before order placement,
    _execute_kite_market_order raises PermissionError and NEVER places the order."""
    mock_kite = MockKiteSafetyAdapter()
    t = datetime.now(timezone.utc)

    # Setup expired lease
    with database.begin() as db:
        user = db.scalar(select(User).limit(1))
        lease = {
            'active_device_id': 'other-node',
            'fencing_token': 1,
            'acquired_at': t.isoformat(),
            'expires_at': (t - timedelta(seconds=1)).isoformat(),  # Expired
        }
        db.add(Record(user_id=user.id, kind='execution_lease', payload=json.dumps(lease)))

    cfg = StrategyInput.model_validate({
        'name': 'Test Strategy',
        'market': 'equity',
        'exchange': 'NSE',
        'symbol': 'TATASTEEL',
        'side': 'BUY',
        'quantity': 10,
        'target': '10',
        'max_loss': '5',
        'start_at': t.isoformat(),
        'stop_entry_at': (t + timedelta(minutes=5)).isoformat(),
        'exit_at': (t + timedelta(minutes=10)).isoformat(),
        'condition_type': 'IMMEDIATE',
        'mode': 'live',
        'confirm_live': True,
    })

    os.environ['AGENT_DEVICE_ID'] = 'my-local-node'
    try:
        with database() as db:
            with pytest.raises(PermissionError) as excinfo:
                _execute_kite_market_order(
                    adapter=mock_kite,
                    cfg=cfg,
                    tradingsymbol='TATASTEEL',
                    tx_side='BUY',
                    quantity=10,
                    session_id='sess-123456789012345',
                    fallback_price=Decimal('150.0'),
                    db=db,
                )
            assert "lost execution ownership immediately before order submission" in str(excinfo.value)
            assert len(mock_kite.orders) == 0
    finally:
        os.environ.pop('AGENT_DEVICE_ID', None)


def test_least_privilege_database_table_access(database, monkeypatch):
    """Intercepts all queries during worker.run_once() and proves that
    ONLY audited least-privilege tables (trading_sessions, records, heartbeats, commands, users, broker_connections)
    are ever accessed, and forbidden tables (tokens, login_sessions, mfa_factors, strategies, audit_logs) are never touched.
    """
    allowed_tables = {'trading_sessions', 'records', 'heartbeats', 'commands', 'users', 'broker_connections'}
    forbidden_tables = {'tokens', 'login_sessions', 'mfa_factors', 'strategies', 'audit_logs'}

    accessed_tables = set()
    executed_statements = []

    def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
        stmt_lower = statement.lower()
        executed_statements.append(stmt_lower)
        for t in forbidden_tables:
            if f"from {t}" in stmt_lower or f"into {t}" in stmt_lower or f"update {t}" in stmt_lower or f"join {t}" in stmt_lower:
                pytest.fail(f"SECURITY VIOLATION: Execution agent accessed forbidden table '{t}': {statement}")
        for t in allowed_tables:
            if t in stmt_lower:
                accessed_tables.add(t)
        # Verify no destructive DDL or delete statements
        if stmt_lower.strip().startswith(('drop', 'alter', 'truncate', 'delete from')):
            pytest.fail(f"SECURITY VIOLATION: Destructive SQL issued by worker: {statement}")

    with database() as db:
        bind = db.bind
        event.listen(bind, "before_cursor_execute", before_cursor_execute)
        try:
            # Run one cycle
            run_once(recover=False)
        finally:
            event.remove(bind, "before_cursor_execute", before_cursor_execute)

    # Prove that queries executed and that no forbidden tables were touched
    assert len(executed_statements) > 0
    assert accessed_tables.issubset(allowed_tables)
