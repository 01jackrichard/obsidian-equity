"""Commit-before-send journal. Never automatically resubmit a previously claimed signal.

The session factory MUST allocate a connection independent of the strategy transaction.
No foreign keys to mutable session rows: journal commits must survive their rollback.
"""
import hashlib
import json
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from .brokers import BrokerError, BrokerAuthenticationError, BrokerTransportAmbiguous, safe_numbers
from .db import OrderIntent, OrderIntentEvent, SessionLocal, now, uid
from .config import settings

journal_sessions = SessionLocal


def _event(db, intent, state, detail=None):
    intent.state = state
    intent.updated = now()
    db.add(OrderIntentEvent(intent_id=intent.id, state=state, detail=json.dumps(detail or {})))


def _finish(intent_id, state, order_id='', error=''):
    with journal_sessions.begin() as db:
        intent = db.scalar(select(OrderIntent).where(OrderIntent.id == intent_id).with_for_update())
        # Reconciliation may already have attached the acknowledgement concurrently.
        if intent.broker_order_id:
            if order_id and intent.broker_order_id != order_id:
                raise BrokerTransportAmbiguous('Conflicting broker order evidence; manual reconciliation required')
            return intent.broker_order_id
        intent.broker_order_id = order_id
        intent.error = error
        _event(db, intent, state, {'broker_order_id': order_id, 'reason': error})
    return order_id


def _reconcile(adapter, intent):
    try:
        orders = adapter.orders()
        request = json.loads(intent.request)
        fields = ('exchange', 'tradingsymbol', 'transaction_type', 'quantity', 'product', 'order_type')
        matches = [order for order in orders if isinstance(order, dict)
                   and order.get('tag') == intent.tag
                   and all(str(order.get(key)) == str(request.get(key)) for key in fields)]
        ids = {str(order['order_id']) for order in matches if order.get('order_id')}
        if len(ids) == 1:
            return _finish(intent.id, 'SUBMITTED', order_id=ids.pop())
    except Exception:
        pass
    raise BrokerTransportAmbiguous('Persisted submission is unresolved; no order was retried')


def submit_once(adapter, *, account, user_id, session_id, signal_id, order, assert_owner, is_exit=False):
    """Return an acknowledged broker ID, or fail closed with durable uncertainty.

    Uniqueness is enforced by the database, not broker tags. Tags only identify
    candidate evidence when recovering an already persisted submission.
    """
    tag = hashlib.sha256((account + ':' + signal_id).encode()).hexdigest()[:20]
    request = safe_numbers({**order, 'tag': tag})
    encoded = json.dumps(request, sort_keys=True, separators=(',', ':'))
    intent_id = uid()
    created = False
    try:
        with journal_sessions.begin() as db:
            if db.bind.dialect.name == 'postgresql':
                lock_key = int.from_bytes(hashlib.sha256(account.encode()).digest()[:8], 'big', signed=True)
                db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': lock_key})
            if not is_exit and not settings.execution_journal_ready and not db.scalar(select(OrderIntent.id).where(
                OrderIntent.account == account, OrderIntent.signal_id == signal_id
            )):
                raise BrokerError('New entries disabled until migration and legacy-order reconciliation: EXECUTION_JOURNAL_READY=false')
            if not is_exit and db.scalar(select(OrderIntent.id).where(
                OrderIntent.account == account, OrderIntent.signal_id != signal_id,
                OrderIntent.state.in_(['SUBMISSION_PENDING', 'SUBMISSION_UNKNOWN'])
            ).limit(1)):
                raise BrokerError('New entries blocked by unresolved broker submission')
            intent = OrderIntent(id=intent_id, account=account, user_id=user_id,
                                 session_id=session_id, signal_id=signal_id, tag=tag,
                                 request=encoded, state='SUBMISSION_PENDING')
            db.add(intent)
            _event(db, intent, 'SUBMISSION_PENDING')
        created = True
    except IntegrityError:
        with journal_sessions() as db:
            intent = db.scalar(select(OrderIntent).where(
                OrderIntent.account == account, OrderIntent.signal_id == signal_id))
            if intent is None:
                raise BrokerTransportAmbiguous('Order journal identity conflict') from None
            # Market-driven limit prices may differ on replay; the persisted request
            # remains authoritative. Quantity/instrument/side must never be repurposed.
            original = json.loads(intent.request)
            for key in ('exchange', 'tradingsymbol', 'transaction_type', 'quantity', 'product'):
                if str(original.get(key)) != str(request.get(key)):
                    raise BrokerTransportAmbiguous('Signal replay differs from persisted order intent')
            if intent.broker_order_id:
                return intent.broker_order_id
            if intent.state in {'REJECTED', 'AUTH_REQUIRED', 'NOT_SUBMITTED'}:
                raise BrokerError('Persisted signal is halted: ' + intent.state)
        return _reconcile(adapter, intent)

    if created:
        try:
            assert_owner()
        except Exception:
            _finish(intent_id, 'NOT_SUBMITTED', error='Execution ownership not confirmed')
            raise
        try:
            response = adapter.place_order(**request)
            order_id = response.get('order_id') if isinstance(response, dict) else response
            if not order_id:
                raise BrokerTransportAmbiguous('Broker acknowledgement missing')
        except BrokerAuthenticationError:
            _finish(intent_id, 'AUTH_REQUIRED', error='Broker reauthentication required')
            raise
        except BrokerTransportAmbiguous:
            _finish(intent_id, 'SUBMISSION_UNKNOWN', error='Broker submission outcome unknown')
            raise
        except BrokerError:
            _finish(intent_id, 'REJECTED', error='Broker rejected submission')
            raise
        except Exception:
            _finish(intent_id, 'SUBMISSION_UNKNOWN', error='Unexpected submission failure')
            raise BrokerTransportAmbiguous('Broker submission outcome unknown; no retry') from None
        # If this commit fails, SUBMISSION_PENDING survives and replay reconciles.
        try:
            return _finish(intent_id, 'SUBMITTED', order_id=str(order_id))
        except Exception:
            raise BrokerTransportAmbiguous('Broker acknowledgement persistence failed; reconcile the saved intent') from None


def reconcile_signal(adapter, account, signal_id):
    """Read-only broker recovery of an existing intent; never places an order."""
    with journal_sessions() as db:
        intent = db.scalar(select(OrderIntent).where(
            OrderIntent.account == account, OrderIntent.signal_id == signal_id))
        if intent is None:
            raise BrokerTransportAmbiguous('No persisted order intent available for reconciliation')
        if intent.broker_order_id:
            return intent.broker_order_id
    return _reconcile(adapter, intent)


def observe_order(account, order_id, update, *, streamed=False):
    """Persist cumulative broker evidence monotonically; never mutate a manual order."""
    with journal_sessions.begin() as db:
        intent = db.scalar(select(OrderIntent).where(OrderIntent.account == account,
            OrderIntent.broker_order_id == str(order_id)).with_for_update())
        if intent is None:
            return None
        if streamed:
            intent.stream_updated = now()
        status = str(update.get('status') or '').upper()
        filled = int(update.get('filled_quantity') or 0)
        average = Decimal(str(update.get('average_price') or 0))
        requested = int(json.loads(intent.request)['quantity'])
        if filled < 0 or filled > requested or not average.is_finite() or (filled > 0 and average <= 0):
            raise BrokerTransportAmbiguous('Invalid broker fill evidence')
        terminal = {'COMPLETE', 'CANCELLED', 'REJECTED'}
        if filled < intent.filled_quantity or (intent.broker_status in terminal and status != intent.broker_status):
            # Older messages cannot undo exposure or reopen a terminal order.
            if filled > intent.filled_quantity:
                raise BrokerTransportAmbiguous('Late fill conflicts with terminal broker state')
            return {'status': intent.broker_status, 'filled_quantity': intent.filled_quantity,
                    'average_price': intent.average_price}
        if status == intent.broker_status and filled == intent.filled_quantity and str(average) == intent.average_price:
            return {'status': status, 'filled_quantity': filled, 'average_price': str(average)}
        if status == 'COMPLETE' and (filled != requested or int(update.get('pending_quantity') or 0) != 0):
            raise BrokerTransportAmbiguous('Inconsistent completed broker order')
        if status not in terminal and status not in {
            'OPEN', 'TRIGGER PENDING', 'PUT ORDER REQ RECEIVED', 'VALIDATION PENDING',
            'OPEN PENDING', 'MODIFY PENDING', 'MODIFY VALIDATION PENDING', 'CANCEL PENDING',
        }:
            return None
        intent.filled_quantity = filled
        intent.average_price = str(average)
        intent.broker_status = status
        state = status if status in terminal else 'PARTIALLY_FILLED' if filled else 'OPEN'
        evidence_fields = {'order_id', 'status', 'filled_quantity', 'pending_quantity', 'quantity',
            'average_price', 'status_message', 'status_message_raw', 'order_timestamp',
            'exchange_timestamp', 'exchange_update_timestamp', 'exchange', 'tradingsymbol',
            'transaction_type', 'product', 'order_type', 'tag'}
        _event(db, intent, state, safe_numbers({key: value for key, value in update.items() if key in evidence_fields}))
        return {'status': status, 'filled_quantity': filled, 'average_price': str(average)}


def ingest_order_event(account, update):
    """WebSocket callback. Only persisted, exactly identified application orders qualify."""
    order_id = update.get('order_id')
    if not order_id:
        return
    with journal_sessions() as db:
        intent = db.scalar(select(OrderIntent).where(OrderIntent.account == account,
            OrderIntent.broker_order_id == str(order_id)))
        if intent is None and update.get('tag'):
            intent = db.scalar(select(OrderIntent).where(OrderIntent.account == account,
                OrderIntent.tag == update['tag']))
            if intent:
                request = json.loads(intent.request)
                if not all(str(update.get(key)) == str(request.get(key)) for key in (
                    'exchange', 'tradingsymbol', 'transaction_type', 'quantity', 'product', 'order_type'
                )):
                    return
                if intent.broker_order_id and intent.broker_order_id != str(order_id):
                    raise BrokerTransportAmbiguous('Conflicting streamed broker order ID')
    if intent is None:
        return
    _finish(intent.id, 'SUBMITTED', order_id=str(order_id))
    return observe_order(account, order_id, update, streamed=True)


def latest_order(account, order_id):
    with journal_sessions() as db:
        intent = db.scalar(select(OrderIntent).where(OrderIntent.account == account,
            OrderIntent.broker_order_id == str(order_id)))
        if intent and intent.broker_status:
            return {'status': intent.broker_status, 'filled_quantity': intent.filled_quantity,
                    'average_price': intent.average_price,
                    'pending_quantity': max(0, int(json.loads(intent.request)['quantity']) - intent.filled_quantity),
                    'status_message': intent.error, 'order_timestamp': intent.updated,
                    'stream_updated': intent.stream_updated}
    return None


def recover_pending(adapter, account, session_ids=None):
    """Reconcile saved submissions without any broker mutation, including crash windows."""
    with journal_sessions() as db:
        query = select(OrderIntent).where(OrderIntent.account == account,
            OrderIntent.state.in_(['SUBMISSION_PENDING', 'SUBMISSION_UNKNOWN', 'SUBMITTED', 'OPEN', 'PARTIALLY_FILLED', 'COMPLETE', 'CANCELLED', 'REJECTED']))
        if session_ids is not None:
            query = query.where(OrderIntent.session_id.in_(session_ids))
        intents = list(db.scalars(query))
    results = []
    for intent in intents:
        try:
            order_id = intent.broker_order_id or _reconcile(adapter, intent)
            history = adapter.order_history(order_id)
            if not isinstance(history, list) or not history:
                raise BrokerTransportAmbiguous('Broker order history unavailable')
            observe_order(account, order_id, history[-1])
            results.append({'session_id': intent.session_id, 'signal_id': intent.signal_id,
                            'order_id': order_id, 'request': json.loads(intent.request),
                            'resolved': True})
        except Exception:
            results.append({'session_id': intent.session_id, 'signal_id': intent.signal_id,
                            'resolved': False})
    return results
