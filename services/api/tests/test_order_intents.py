import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app import order_intents as journal
from app.brokers import BrokerError, BrokerTransportAmbiguous
from app.db import OrderIntent, OrderIntentEvent


class Broker:
    def __init__(self):
        self.calls = 0
        self.book = []
        self.lock = threading.Lock()

    def place_order(self, **request):
        with self.lock:
            self.calls += 1
            self.book.append({**request, 'order_id': 'broker-1'})
        return {'order_id': 'broker-1'}

    def orders(self):
        return self.book


def submit(broker, **changes):
    args = dict(account='account', user_id='user', session_id='session', signal_id='signal',
                order={'exchange': 'NSE', 'tradingsymbol': 'TEST', 'transaction_type': 'BUY',
                       'quantity': 10, 'product': 'MIS', 'order_type': 'MARKET', 'live_confirmed': True},
                assert_owner=lambda: None)
    args.update(changes)
    return journal.submit_once(broker, **args)


def test_persisted_intent_exists_before_broker_call(database):
    class InspectBroker(Broker):
        def place_order(self, **request):
            with journal.journal_sessions() as db:
                intent = db.scalar(select(OrderIntent))
                assert intent.state == 'SUBMISSION_PENDING'
                assert json.loads(intent.request)['quantity'] == 10
            return super().place_order(**request)
    broker = InspectBroker()
    assert submit(broker) == 'broker-1'
    assert submit(broker) == 'broker-1'
    assert broker.calls == 1


def test_concurrent_duplicate_signals_submit_once(database):
    broker = Broker()
    def attempt(_):
        try:
            return submit(broker)
        except BrokerTransportAmbiguous:
            return 'pending'
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(16)))
    assert broker.calls == 1
    assert set(results) <= {'broker-1', 'pending'}
    with journal.journal_sessions() as db:
        assert len(list(db.scalars(select(OrderIntent)))) == 1


def test_timeout_without_evidence_never_retries(database):
    class TimeoutBroker(Broker):
        def place_order(self, **request):
            self.calls += 1
            raise BrokerTransportAmbiguous('timeout')
    broker = TimeoutBroker()
    for _ in range(3):
        with pytest.raises(BrokerTransportAmbiguous):
            submit(broker)
    assert broker.calls == 1
    with journal.journal_sessions() as db:
        assert db.scalar(select(OrderIntent)).state == 'SUBMISSION_UNKNOWN'


def test_lost_ack_recovers_exact_order_without_resubmission(database):
    class LostAck(Broker):
        def place_order(self, **request):
            super().place_order(**request)
            raise BrokerTransportAmbiguous('lost acknowledgement')
    broker = LostAck()
    with pytest.raises(BrokerTransportAmbiguous):
        submit(broker)
    assert submit(broker) == 'broker-1'
    assert broker.calls == 1


def test_crash_after_claim_before_network_is_not_retried(database):
    class Crash(BaseException):
        pass
    broker = Broker()
    def crash():
        raise Crash()
    with pytest.raises(Crash):
        submit(broker, assert_owner=crash)
    with pytest.raises(BrokerTransportAmbiguous):
        submit(broker)
    assert broker.calls == 0


def test_acknowledgement_commit_failure_is_recoverable(database, monkeypatch):
    broker = Broker()
    original = journal._finish
    def fail(*args, **kwargs):
        raise RuntimeError('database unavailable')
    monkeypatch.setattr(journal, '_finish', fail)
    with pytest.raises(BrokerTransportAmbiguous):
        submit(broker)
    monkeypatch.setattr(journal, '_finish', original)
    assert submit(broker) == 'broker-1'
    assert broker.calls == 1


def test_parent_rollback_cannot_erase_journal(database):
    broker = Broker()
    with pytest.raises(RuntimeError):
        with database.begin() as db:
            assert submit(broker) == 'broker-1'
            raise RuntimeError('strategy transaction rolled back')
    assert submit(broker) == 'broker-1'
    assert broker.calls == 1


def test_conflicting_broker_candidates_remain_unresolved(database):
    class LostAck(Broker):
        def place_order(self, **request):
            super().place_order(**request)
            self.book.append({**request, 'order_id': 'broker-2'})
            raise BrokerTransportAmbiguous('lost acknowledgement')
    broker = LostAck()
    with pytest.raises(BrokerTransportAmbiguous):
        submit(broker)
    with pytest.raises(BrokerTransportAmbiguous):
        submit(broker)
    assert broker.calls == 1


def test_rejected_intent_is_not_resubmitted(database):
    class Reject(Broker):
        def place_order(self, **request):
            self.calls += 1
            raise BrokerError('insufficient margin')
    broker = Reject()
    for _ in range(2):
        with pytest.raises(BrokerError):
            submit(broker)
    assert broker.calls == 1
    with journal.journal_sessions() as db:
        assert [e.state for e in db.scalars(select(OrderIntentEvent).order_by(OrderIntentEvent.created))] == [
            'SUBMISSION_PENDING', 'REJECTED']


def test_stream_updates_are_monotonic_and_duplicate_safe(database):
    broker = Broker()
    submit(broker)
    event = {**broker.book[0], 'status': 'OPEN', 'filled_quantity': 4, 'average_price': '100'}
    journal.ingest_order_event('account', event)
    journal.ingest_order_event('account', event)
    with journal.journal_sessions() as db:
        assert db.scalar(select(OrderIntent)).filled_quantity == 4
        assert len(list(db.scalars(select(OrderIntentEvent)))) == 3
    journal.ingest_order_event('account', {**event, 'filled_quantity': 2})
    assert journal.latest_order('account', 'broker-1')['filled_quantity'] == 4
    journal.ingest_order_event('account', {**event, 'status': 'COMPLETE', 'filled_quantity': 10})
    journal.ingest_order_event('account', event)
    assert journal.latest_order('account', 'broker-1')['status'] == 'COMPLETE'
    assert journal.latest_order('account', 'broker-1')['filled_quantity'] == 10


def test_stream_ignores_manual_orders_and_wrong_accounts(database):
    broker = Broker()
    submit(broker)
    event = {**broker.book[0], 'status': 'COMPLETE', 'filled_quantity': 10, 'average_price': '100'}
    journal.ingest_order_event('unrelated-account', event)
    journal.ingest_order_event('account', {**event, 'order_id': 'manual', 'tag': 'manual'})
    assert journal.latest_order('account', 'broker-1') is None


def test_stream_can_recover_acknowledgement_before_http_response(database):
    class StreamFirst(Broker):
        def place_order(self, **request):
            result = super().place_order(**request)
            journal.ingest_order_event('account', {**self.book[0], 'status': 'COMPLETE',
                'filled_quantity': 10, 'average_price': '100'})
            return result
    broker = StreamFirst()
    assert submit(broker) == 'broker-1'
    assert journal.latest_order('account', 'broker-1')['status'] == 'COMPLETE'


def test_execution_diagnostics_are_owner_scoped(logged, users, database):
    broker = Broker()
    submit(broker, user_id=users[0])
    submit(Broker(), user_id=users[1], account='other-account', signal_id='other-signal')
    result = logged.get('/api/executions')
    assert result.status_code == 200
    assert len(result.json()) == 1
    execution_id = result.json()[0]['execution_id']
    assert logged.get(f'/api/executions/{execution_id}/events').status_code == 200
    with journal.journal_sessions() as db:
        other = db.scalar(select(OrderIntent).where(OrderIntent.user_id == users[1]))
        assert logged.get(f'/api/executions/{other.id}/events').status_code == 404


def test_unresolved_account_intent_blocks_new_entries_but_allows_owned_exit(database):
    class Timeout(Broker):
        def place_order(self, **request):
            raise BrokerTransportAmbiguous('timeout')
    with pytest.raises(BrokerTransportAmbiguous):
        submit(Timeout())
    broker = Broker()
    with pytest.raises(BrokerError, match='unresolved'):
        submit(broker, signal_id='different-entry')
    assert broker.calls == 0
    assert submit(broker, signal_id='owned-exit', is_exit=True) == 'broker-1'


def test_startup_recovers_journal_without_resubmission(database):
    class LostAck(Broker):
        def place_order(self, **request):
            super().place_order(**request)
            raise BrokerTransportAmbiguous('lost response')
        def order_history(self, order_id):
            return [{'order_id': order_id, 'status': 'COMPLETE',
                     'filled_quantity': 10, 'pending_quantity': 0, 'average_price': '100'}]
    broker = LostAck()
    with pytest.raises(BrokerTransportAmbiguous):
        submit(broker)
    result = journal.recover_pending(broker, 'account', ['session'])
    assert result[0]['resolved'] is True
    assert result[0]['order_id'] == 'broker-1'
    assert broker.calls == 1


def test_migration_cutover_gate_blocks_new_entries(database, monkeypatch):
    monkeypatch.setattr(journal.settings, 'execution_journal_ready', False)
    broker = Broker()
    with pytest.raises(BrokerError, match='EXECUTION_JOURNAL_READY'):
        submit(broker)
    assert broker.calls == 0
