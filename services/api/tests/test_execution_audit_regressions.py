"""Isolated regression tests: no real broker, account, or database access."""
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest

from app.brokers import BrokerTransportAmbiguous, KiteAdapter
from app.db import Command, Record
from app.worker import _execute_kite_market_order, _verify_execution_ownership, run_once
from app.worker import _confirm_broker_flat


@pytest.mark.parametrize('method,path', [
    ('POST', '/orders/regular'), ('PUT', '/orders/regular/1'),
    ('DELETE', '/orders/regular/1'), ('POST', '/gtt/triggers'),
])
@pytest.mark.parametrize('failure', ['server', 'json', 'shape', 'protocol'])
def test_uncertain_mutation_is_never_a_definitive_rejection(method, path, failure):
    calls = []
    def handler(request):
        calls.append(request)
        if failure == 'protocol':
            raise httpx.RemoteProtocolError('sensitive transport details')
        if failure == 'server':
            return httpx.Response(502, text='upstream failed')
        if failure == 'shape':
            return httpx.Response(200, json=[])
        return httpx.Response(200, text='truncated response')
    adapter = KiteAdapter('fake', httpx.MockTransport(handler), api_key='fake')
    with pytest.raises(BrokerTransportAmbiguous) as exc:
        adapter._request(method, path)
    assert len(calls) == 1
    assert 'sensitive' not in str(exc.value)


def test_missing_order_id_is_unknown_submission():
    adapter = KiteAdapter('fake', httpx.MockTransport(
        lambda request: httpx.Response(200, json={'status': 'success', 'data': {}})
    ), api_key='fake')
    with pytest.raises(BrokerTransportAmbiguous):
        adapter._request('POST', '/orders/regular')


@pytest.mark.parametrize('token,allowed', [('6', False), ('7', True), ('8', False)])
def test_exact_fencing_epoch_required(database, monkeypatch, token, allowed):
    monkeypatch.setenv('AGENT_DEVICE_ID', 'node')
    monkeypatch.setenv('AGENT_FENCING_TOKEN', token)
    with database.begin() as db:
        db.add(Record(user_id='test', kind='execution_lease', payload=json.dumps({
            'active_device_id': 'node', 'fencing_token': 7,
            'expires_at': (datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(),
        })))
    with database() as db:
        assert _verify_execution_ownership(db)[0] is allowed


@pytest.mark.parametrize('filled,pending', [(0, 0), (4, 6)])
def test_complete_requires_consistent_fill_evidence(filled, pending):
    adapter = SimpleNamespace(order_history=lambda oid: [{
        'status': 'COMPLETE', 'filled_quantity': filled,
        'pending_quantity': pending, 'average_price': '100',
    }])
    cfg = SimpleNamespace(market='equity', contract_type='equity', option_type=None, exchange='NSE')
    with pytest.raises(BrokerTransportAmbiguous):
        _execute_kite_market_order(adapter, cfg, 'TEST', 'BUY', 10, 'session',
                                   Decimal('100'), existing_order_id='known')


def test_strategy_worker_does_not_consume_other_command_queues(database, monkeypatch):
    monkeypatch.delenv('AGENT_DEVICE_ID', raising=False)
    with database.begin() as db:
        db.add_all([Command(user_id='test', session_id='test', kind=kind, key=kind)
                    for kind in ('direct_order', 'kill_switch_broker')])
    run_once()
    from sqlalchemy import select
    with database() as db:
        assert all(not cmd.done for cmd in db.scalars(select(Command)))


@pytest.mark.parametrize('trade_qty,net_qty,expected', [(10, 0, True), (4, 0, False), (10, 6, False)])
def test_completion_requires_broker_trades_and_position(trade_qty, net_qty, expected):
    cfg = SimpleNamespace(exchange='NSE', product='MIS', side='BUY')
    trade = {'order_id': 'exit', 'trade_id': 'fill', 'exchange': 'NSE',
             'tradingsymbol': 'TEST', 'transaction_type': 'SELL', 'quantity': trade_qty}
    adapter = SimpleNamespace(
        trades=lambda: [trade, trade],  # duplicate evidence cannot inflate executed quantity
        positions=lambda: {'net': [{'exchange': 'NSE', 'tradingsymbol': 'TEST',
                                   'product': 'MIS', 'quantity': net_qty}]},
    )
    assert _confirm_broker_flat(adapter, cfg, 'TEST', {'exit_order_id': 'exit', 'entered': 10}) is expected


def test_missing_broker_reconciliation_cannot_confirm_closed():
    assert not _confirm_broker_flat(SimpleNamespace(), SimpleNamespace(), 'TEST', {'exit_order_id': 'exit'})


@pytest.mark.parametrize('delete_succeeds', [True, False])
def test_unconfirmed_gtt_cancellation_is_never_reported_safe(delete_succeeds):
    from app.gtt_helper import cancel_or_reconcile_safety_gtt
    class Gtt:
        def _request(self, method, path, **kwargs):
            if method == 'DELETE' and not delete_succeeds:
                raise BrokerTransportAmbiguous('timeout')
            return {'status': 'active'} if method == 'GET' else {'trigger_id': 42}
    assert cancel_or_reconcile_safety_gtt(Gtt(), 42) == ('UNKNOWN', None)


def test_gtt_trigger_after_successful_delete_is_adopted():
    from app.gtt_helper import cancel_or_reconcile_safety_gtt
    class Gtt:
        deleted = False
        def _request(self, method, path, **kwargs):
            if method == 'DELETE':
                self.deleted = True
                return {'trigger_id': 42}
            if self.deleted:
                return {'status': 'triggered', 'orders': [{'result': {'order_result': {'order_id': 'exit'}}}]}
            return {'status': 'active'}
    assert cancel_or_reconcile_safety_gtt(Gtt(), 42) == ('TRIGGERED', 'exit')


@pytest.mark.parametrize('operation', ['place_order', 'modify_order', 'cancel_order', 'gtt'])
def test_every_broker_mutation_rechecks_ownership(operation):
    from app.brokers import OwnedBroker
    called = []
    target = SimpleNamespace(place_order=lambda **kw: called.append('place'),
        modify_order=lambda **kw: called.append('modify'), cancel_order=lambda **kw: called.append('cancel'),
        _request=lambda *args, **kw: called.append('gtt'))
    def deny():
        raise PermissionError('lease lost')
    adapter = OwnedBroker(target, deny)
    with pytest.raises(PermissionError):
        if operation == 'gtt':
            adapter._request('DELETE', '/gtt/triggers/42')
        else:
            getattr(adapter, operation)()
    assert called == []


def test_missing_local_owner_cannot_submit_even_outside_railway(database, monkeypatch):
    monkeypatch.delenv('AGENT_DEVICE_ID', raising=False)
    monkeypatch.delenv('RAILWAY_ENVIRONMENT', raising=False)
    with database() as db:
        assert _verify_execution_ownership(db, for_live_broker=True)[0] is False


def test_lease_lookup_is_scoped_to_execution_account(database, monkeypatch):
    monkeypatch.setenv('AGENT_DEVICE_ID', 'node-a')
    monkeypatch.setenv('AGENT_FENCING_TOKEN', '1')
    with database.begin() as db:
        for user, node, epoch in [('user-a', 'node-a', 1), ('user-b', 'node-b', 2)]:
            db.add(Record(user_id=user, kind='execution_lease', payload=json.dumps({
                'active_device_id': node, 'fencing_token': epoch,
                'expires_at': (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()})))
    with database() as db:
        assert _verify_execution_ownership(db, for_live_broker=True, user_id='user-a')[0] is True
        assert _verify_execution_ownership(db, for_live_broker=True, user_id='user-b')[0] is False
