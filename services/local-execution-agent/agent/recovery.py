"""Startup broker reconciliation and crash-recovery engine."""
import json
import logging
from typing import Dict, Any, List, Optional
from sqlalchemy import select

log = logging.getLogger('execution_agent.recovery')


class BrokerReconciliationEngine:
    """Reconciles in-flight orders and database state against Zerodha after restart or disconnection."""

    def __init__(self, db_session_factory, kite_adapter_factory=None):
        self.db_session_factory = db_session_factory
        self.kite_adapter_factory = kite_adapter_factory

    def reconcile_on_startup(self) -> Dict[str, Any]:
        """Scans database for unfinalized sessions and reconciles them with Zerodha."""
        log.info("Starting broker reconciliation...")
        report = {
            'scanned_sessions': 0,
            'reconciled_orders': 0,
            'hanging_orders': 0,
            'active_positions': 0,
            'details': [],
        }

        try:
            with self.db_session_factory() as db:
                from app.db import TradingSession, Record, User
                from app.brokers import KiteAdapter
                from app.market_feed import get_active_kite_adapter

                # Find non-terminal sessions
                terminal_states = {'COMPLETED', 'STOPPED', 'FAILED', 'MANUAL_INTERVENTION_REQUIRED'}
                sessions = list(
                    db.scalars(
                        select(TradingSession)
                        .where(TradingSession.state.not_in(terminal_states))
                    )
                )
                report['scanned_sessions'] = len(sessions)
                log.info(f"Found {len(sessions)} non-terminal sessions to reconcile")

                for s in sessions:
                    try:
                        d = json.loads(s.data or '{}')
                        session_detail = {
                            'session_id': s.id,
                            'state': s.state,
                            'tradingsymbol': d.get('tradingsymbol') or d.get('symbol'),
                            'orders_checked': [],
                        }

                        # Check if user has active Kite adapter
                        adapter = None
                        if self.kite_adapter_factory:
                            adapter = self.kite_adapter_factory(s.user_id)
                        else:
                            try:
                                adapter, _ = get_active_kite_adapter(db, s.user_id)
                            except Exception:
                                adapter = None

                        if not adapter:
                            session_detail['error'] = 'No active Kite adapter for user'
                            report['details'].append(session_detail)
                            continue

                        # Check in-flight order IDs
                        order_ids = []
                        if d.get('last_order_id'):
                            order_ids.append(d.get('last_order_id'))
                        if d.get('entry_order_id') and d.get('entry_order_id') not in order_ids:
                            order_ids.append(d.get('entry_order_id'))
                        if d.get('exit_order_id') and d.get('exit_order_id') not in order_ids:
                            order_ids.append(d.get('exit_order_id'))

                        for oid in order_ids:
                            try:
                                if hasattr(adapter, 'get_order_status'):
                                    order_status = adapter.get_order_status(str(oid))
                                else:
                                    history = adapter.order_history(str(oid)) or []
                                    order_status = history[-1] if isinstance(history, list) and history else (history if isinstance(history, dict) else {})
                                report['reconciled_orders'] += 1
                                session_detail['orders_checked'].append({
                                    'order_id': str(oid),
                                    'status': order_status.get('status'),
                                    'filled_quantity': order_status.get('filled_quantity', 0),
                                    'average_price': order_status.get('average_price', 0.0),
                                })
                                # Update session data if order filled or cancelled
                                if order_status.get('status') == 'COMPLETE':
                                    d['reconciled_at'] = str(order_status.get('order_timestamp'))
                                    d['broker_status'] = 'COMPLETE'
                                    s.data = json.dumps(d)
                            except Exception as oe:
                                log.warning(f"Failed to check order {oid} for session {s.id}: {oe}")
                                report['hanging_orders'] += 1

                        report['details'].append(session_detail)

                    except Exception as se:
                        log.warning(f"Error reconciling session {s.id}: {se}")

                db.commit()
                log.info(f"Reconciliation completed: {report['reconciled_orders']} orders checked")

        except Exception as e:
            log.exception(f"Startup reconciliation failed: {e}")
            report['error'] = str(e)

        return report
