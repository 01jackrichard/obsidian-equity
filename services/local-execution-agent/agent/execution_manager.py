"""Central Execution Manager orchestrating the trading loop, cloud leases, and broker feeds."""
import sys
import time
import signal
import logging
import threading
from typing import Optional, Dict, Any

from .bootstrap import AgentConfig
from .connectivity import CloudAgentClient
from .heartbeat import HeartbeatWorker
from .websocket_feed import KiteWebSocketFeed
from .gtt_manager import GTTOrderManager
from .recovery import BrokerReconciliationEngine

log = logging.getLogger('execution_agent.manager')


class ExecutionManager:
    """Manages local execution lifecycle, cloud lease fencing, and trading iteration loop."""

    def __init__(self, config: AgentConfig):
        self.config = config
        self.client = CloudAgentClient(
            api_origin=config.api_origin,
            device_id=config.device_id,
            agent_token=config.agent_token,
        )
        
        self.is_running = False
        self.has_lease = False
        self.agent_state = 'STOPPED'
        self.last_error: Optional[str] = None
        self._saw_active_session = False
        self.recovery_ready = False
        self.fencing_token = 0
        self.lease_expires_at = 0.0
        self.last_lease_attempt = 0.0
        
        self.total_ticks = 0
        self.successful_ticks = 0
        self.failed_ticks = 0
        self.active_sessions_count = 0
        self.start_time = 0.0
        self.last_ip_check_at = 0.0
        self.current_public_ip: Optional[str] = None
        self.last_tick_ms: float = 0.0
        self._wake_event = threading.Event()
        self._last_ws_wake = 0.0
        
        # Optional WebSocket feed & GTT manager
        self.ws_feed: Optional[KiteWebSocketFeed] = None
        self.gtt_manager: Optional[GTTOrderManager] = None
        
        # Heartbeat worker
        self.heartbeat = HeartbeatWorker(
            client=self.client,
            interval_seconds=config.heartbeat_interval_seconds,
            get_metrics_callback=self._gather_telemetry_metrics,
            on_standby_callback=self._handle_cloud_standby,
            on_stop_requested_callback=self.stop,
        )

    def _setup_signal_handlers(self) -> None:
        """Registers OS signal traps for graceful shutdown."""
        def handler(signum, frame):
            log.info(f"Received OS shutdown signal ({signum}). Initiating graceful termination...")
            self.stop()
            
        signal.signal(signal.SIGINT, handler)
        signal.signal(signal.SIGTERM, handler)

    def _handle_cloud_standby(self) -> None:
        """Invoked when Cloud API reports this machine is deactivated or placed on standby."""
        log.warning("Local execution set to STANDBY by Cloud Platform. Halting active trading ticks.")
        self.has_lease = False

    def _gather_telemetry_metrics(self) -> Dict[str, Any]:
        """Provides runtime statistics to the periodic heartbeat."""
        uptime = time.time() - self.start_time if self.start_time else 0.0
        return {
            'uptime_seconds': int(uptime),
            'total_ticks': self.total_ticks,
            'successful_ticks': self.successful_ticks,
            'failed_ticks': self.failed_ticks,
            'has_lease': self.has_lease,
            'agent_status': self.agent_state,
            'active_sessions_count': self.active_sessions_count,
            'broker_connected': bool(self.ws_feed and self.ws_feed.is_connected),
            'use_websocket': self.config.use_websocket,
            'last_tick_ms': round(self.last_tick_ms, 2),
            'critical_error': self.last_error,
            'ip_mismatch': bool(
                self.config.whitelisted_public_ip
                and self.current_public_ip
                and self.current_public_ip != self.config.whitelisted_public_ip
            ),
        }

    def _ensure_lease(self) -> bool:
        """Maintains the 30-second execution lease with the Cloud platform."""
        now = time.time()
        # Renew lease every 15 seconds (before 30-second expiry)
        if self.has_lease and (now < self.lease_expires_at - 10.0):
            return True

        if now - self.last_lease_attempt < 3.0:
            return self.has_lease

        self.last_lease_attempt = now
        try:
            import os
            res = self.client.acquire_execution_lease()
            is_leader = bool(res.get('acquired') and res.get('is_fenced_leader', True))
            if is_leader:
                self.has_lease = True
                self.fencing_token = int(res.get('fencing_token', 0) or 0)
                os.environ['AGENT_FENCING_TOKEN'] = str(self.fencing_token)
                self.lease_expires_at = now + float(res.get('lease_duration_seconds', 30.0))
                return True
            else:
                if self.has_lease:
                    log.warning(f"Execution lease lost: {res.get('message') or res.get('reason')}")
                self.has_lease = False
                os.environ.pop('AGENT_FENCING_TOKEN', None)
                return False
        except Exception as e:
            if self.has_lease:
                log.warning(f"Could not renew execution lease: {e}")
            if now >= self.lease_expires_at:
                self.has_lease = False
                import os
                os.environ.pop('AGENT_FENCING_TOKEN', None)
            return self.has_lease

    def start(self) -> None:
        """Starts the local trading execution engine."""
        self._setup_signal_handlers()
        self.is_running = True
        self.agent_state = 'STARTING'
        self.start_time = time.time()
        import os
        os.environ['AGENT_DEVICE_ID'] = self.config.device_id
        log.info(f"Starting Matrix Market Execution Agent on {self.config.device_name} (ID: {self.config.device_id[:12]}...)")

        # 1. Start background heartbeat
        self.heartbeat.start()

        # 2. Setup WebSocket feed only if a real BrokerConnection access_token exists
        if self.config.use_websocket:
            try:
                from app.db import SessionLocal, BrokerConnection, Record
                import json
                from app.brokers import decrypt
                from app.market_feed import get_kite_app_config
                from sqlalchemy import select
                access_token = None
                broker_account = None
                ws_api_key = self.config.kite_api_key
                with SessionLocal() as db:
                    owner_id = None
                    for device_record in db.scalars(select(Record).where(Record.kind == 'execution_device')):
                        if json.loads(device_record.payload).get('device_id') == self.config.device_id:
                            owner_id = device_record.user_id
                            break
                    conn = db.get(BrokerConnection, owner_id) if owner_id else None
                    if conn and conn.encrypted_token:
                        broker_account = conn.account
                        access_token = decrypt(conn.encrypted_token)
                        if not ws_api_key:
                            ws_api_key = (get_kite_app_config(db, conn.user_id) or {}).get('api_key')
                if access_token and ws_api_key:
                    from app.order_intents import ingest_order_event
                    def _on_order_event(event):
                        ingest_order_event(broker_account, event)
                        self._wake_event.set()
                    self.ws_feed = KiteWebSocketFeed(ws_api_key, access_token,
                        on_order_update=_on_order_event)
                    self.ws_feed.start()
                    try:
                        from app.market_feed import set_websocket_feed
                        set_websocket_feed(self.ws_feed)
                        log.info("Registered KiteWebSocketFeed with app.market_feed")
                    except ImportError:
                        pass
                else:
                    log.info("No active Kite access token found at startup; using REST market feed.")
            except Exception as e:
                log.warning(f"Could not initialize WebSocket feed: {e}")

        # 3. GTT safety is handled per-user via app.gtt_helper using the active KiteAdapter
        self.gtt_manager = None

        # 4. Perform startup recovery / reconciliation
        self._run_startup_recovery()

        # 5. Enter main execution loop
        log.info("Entering main execution loop...")
        while self.is_running:
            cycle_started = time.monotonic()
            try:
                self._execute_tick()
            except Exception as e:
                log.exception(f"Unexpected error in execution tick: {e}")
                self.failed_ticks += 1

            # Processing time already counts toward the polling interval.
            # Never add another full interval after a slow network/DB cycle.
            elapsed = time.monotonic() - cycle_started
            self.last_tick_ms = elapsed * 1000.0
            remaining = self.config.poll_interval_seconds - elapsed
            if self.is_running and remaining > 0:
                self._wake_event.wait(timeout=remaining)
            self._wake_event.clear()

        self._shutdown()

    def _execute_tick(self) -> None:
        """Executes a single trading evaluation cycle gated by the cloud lease."""
        self.total_ticks += 1

        # Check cloud lease fence
        if not self._ensure_lease():
            self.agent_state = 'CONNECTED'
            log.debug("No active execution lease; standing by...")
            return

        self.agent_state = 'ACTIVE'

        if not self.recovery_ready:
            self._run_startup_recovery()
            if not self.recovery_ready:
                self.agent_state = 'RECOVERING'
                return

        # Periodic fail-closed public IPv4 verification against Kite whitelist
        now = time.time()
        if self.config.whitelisted_public_ip and (now - self.last_ip_check_at >= 60.0):
            import os
            from .device import get_public_ip
            self.last_ip_check_at = now
            detected_ip = get_public_ip() or get_public_ip()
            if detected_ip:
                self.current_public_ip = detected_ip
            os.environ['AGENT_WHITELISTED_IP'] = self.config.whitelisted_public_ip
            os.environ['AGENT_PUBLIC_IP'] = self.current_public_ip or ''
            if self.current_public_ip != self.config.whitelisted_public_ip:
                log.error(
                    f"Public IPv4 mismatch (detected={self.current_public_ip}, "
                    f"whitelisted={self.config.whitelisted_public_ip}). Live broker orders blocked."
                )

        # Execute trading cycle
        try:
            # Import worker run_once
            from app.worker import run_once, TERMINAL
            from app.db import SessionLocal, TradingSession
            from sqlalchemy import select, func
            # Apply stop requests before evaluating positions. A queue of new
            # dashboard orders must not delay existing-position stop losses.
            self._process_kill_switch_broker()
            ran = run_once(recover=False)
            if ran:
                self.successful_ticks += 1
            self._process_direct_orders()
            with SessionLocal() as db:
                active_cnt = int(
                    db.scalar(
                        select(func.count(TradingSession.id))
                        .where(TradingSession.state.not_in({'COMPLETED', 'STOPPED', 'FAILED'}))
                    ) or 0
                )
                self.active_sessions_count = active_cnt
                manual_count = int(db.scalar(select(func.count(TradingSession.id)).where(
                    TradingSession.state == 'MANUAL_INTERVENTION_REQUIRED')) or 0)
                if manual_count:
                    self.agent_state = 'ATTENTION_REQUIRED'
                    self.last_error = 'Manual reconciliation required; unresolved sessions remain active'
                if active_cnt > 0:
                    self._saw_active_session = True
                elif self._saw_active_session and active_cnt == 0:
                    log.info("All authorized strategies finished with no remaining active sessions — stopping agent cleanly.")
                    self.stop()
        except ImportError as e:
            self.failed_ticks += 1
            self.agent_state = 'ERROR'
            self.last_error = str(e)
            log.error(f"Cannot import core trading engine (app.worker): {e}")
        except Exception as e:
            self.failed_ticks += 1
            self.agent_state = 'ERROR'
            self.last_error = str(e)
            log.error(f"Error executing trading worker tick: {e}")

    def _process_direct_orders(self) -> None:
        """Executes any pending Direct DMA orders queued by the Cloud API from this whitelisted laptop."""
        import json
        import os
        try:
            from sqlalchemy import select
            from app.db import SessionLocal, Command, Record, BrokerConnection
            from app.market_feed import get_active_kite_adapter
            from app.order_intents import submit_once
            from app.worker import _verify_execution_ownership
            from app.config import settings
            from app.brokers import BrokerTransportAmbiguous
        except ImportError:
            return

        try:
            with SessionLocal() as db:
                cmds = list(
                    db.scalars(
                        select(Command)
                        .where(Command.kind == 'direct_order', Command.done == False)  # noqa: E712
                        .with_for_update(skip_locked=True)
                    )
                )
                for cmd in cmds:
                    allowed, _ = _verify_execution_ownership(db, for_live_broker=True,
                        user_id=cmd.user_id, device_id=self.config.device_id, fencing_token=self.fencing_token)
                    if not allowed:
                        continue
                    cmd.done = True
                    db.flush()
                    req_rec = db.scalar(
                        select(Record)
                        .where(Record.user_id == cmd.user_id, Record.session_id == cmd.session_id, Record.kind == 'direct_order_req')
                        .limit(1)
                    )
                    if not req_rec:
                        db.add(Record(
                            user_id=cmd.user_id,
                            session_id=cmd.session_id,
                            kind='direct_order_res',
                            payload=json.dumps({'ok': False, 'error': 'Missing direct order request payload'}),
                        ))
                        continue
                    try:
                        order_params = json.loads(req_rec.payload or '{}')
                        created_at = order_params.pop('created_at', None)
                        order_params.pop('request_fingerprint', None)
                        whitelisted_ip = os.getenv('AGENT_WHITELISTED_IP')
                        current_ip = os.getenv('AGENT_PUBLIC_IP')
                        if whitelisted_ip and current_ip != whitelisted_ip:
                            raise RuntimeError(
                                f"Outbound public IPv4 mismatch (detected={current_ip or 'Unknown'}, whitelisted={whitelisted_ip})."
                            )
                        adapter, conn = get_active_kite_adapter(db, cmd.user_id)
                        if not adapter or not conn:
                            raise RuntimeError('Active Zerodha Kite session expired or not connected.')
                        def assert_owner():
                            if not settings.live_trading_enabled:
                                raise PermissionError('New live entries are disabled')
                            from datetime import datetime, timezone
                            if not created_at or (datetime.now(timezone.utc) - datetime.fromisoformat(created_at)).total_seconds() > 20:
                                raise PermissionError('Direct order expired before submission')
                            ok, reason = _verify_execution_ownership(db, for_live_broker=True,
                                user_id=cmd.user_id, device_id=self.config.device_id, fencing_token=self.fencing_token)
                            if not ok:
                                raise PermissionError(reason)
                        connection = db.get(BrokerConnection, cmd.user_id)
                        order_id = submit_once(adapter,
                            account=connection.account if connection else cmd.user_id,
                            user_id=cmd.user_id, session_id=cmd.session_id,
                            signal_id=f'direct:{cmd.session_id}', order=order_params, assert_owner=assert_owner)
                        db.add(Record(
                            user_id=cmd.user_id,
                            session_id=cmd.session_id,
                            kind='direct_order_res',
                            payload=json.dumps({'ok': True, 'order_id': order_id}),
                        ))
                    except Exception as oe:
                        log.warning(f"Direct DMA order failed on local agent: {oe}")
                        db.add(Record(
                            user_id=cmd.user_id,
                            session_id=cmd.session_id,
                            kind='direct_order_res',
                            payload=json.dumps({'ok': False, 'error': str(oe),
                                'state': 'SUBMISSION_UNKNOWN' if isinstance(oe, BrokerTransportAmbiguous) else 'FAILED'}),
                        ))
                if cmds:
                    db.commit()
        except Exception as e:
            log.warning(f"Error processing direct orders: {e}")

    def _process_kill_switch_broker(self) -> None:
        """Request strategy-owned exits; never cancel or flatten unfamiliar broker exposure.

        The shared worker owns cancellation, protection races, and confirmed exits.
        Legacy kill-switch commands cannot bypass that lifecycle.
        """
        import json
        from sqlalchemy import select
        from app.db import SessionLocal, Command, Record, TradingSession
        from app.worker import TERMINAL, _verify_execution_ownership
        with SessionLocal.begin() as db:
            commands = list(db.scalars(select(Command).where(
                Command.kind == 'kill_switch_broker', Command.done == False
            ).with_for_update(skip_locked=True)))
            for command in commands:
                allowed, reason = _verify_execution_ownership(db, for_live_broker=True,
                    user_id=command.user_id, device_id=self.config.device_id,
                    fencing_token=self.fencing_token)
                if not allowed:
                    continue
                requested = 0
                for session in db.scalars(select(TradingSession).where(
                    TradingSession.user_id == command.user_id,
                    TradingSession.state.not_in(TERMINAL)
                ).with_for_update()):
                    data = json.loads(session.data or '{}')
                    data['emergency'] = True
                    data['entry_cancelled'] = True
                    data['protective_action'] = 'EMERGENCY_KILL_SWITCH'
                    session.data = json.dumps(data)
                    requested += 1
                command.done = True
                db.add(Record(user_id=command.user_id, session_id=command.session_id,
                    kind='kill_switch_res', payload=json.dumps({
                        'ok': True, 'cancelled_orders': 0, 'squared_off': [],
                        'requested_sessions': requested,
                        'errors': [],
                        'message': 'Strategy exits requested; manual broker positions and orders were not changed',
                    })))

    def _run_startup_recovery(self) -> None:
        """Executes broker recovery on startup."""
        log.info("Running broker crash-recovery and order reconciliation check...")
        try:
            if not self._ensure_lease():
                return
            import json
            from sqlalchemy import select
            from app.db import SessionLocal, TradingSession, Record, BrokerConnection
            from app.worker import run_once, _verify_execution_ownership
            from app.market_feed import get_active_kite_adapter
            from app.order_intents import recover_pending
            with SessionLocal.begin() as db:
                sessions = list(db.scalars(select(TradingSession).where(
                    TradingSession.state.not_in({'COMPLETED', 'STOPPED', 'FAILED'})
                ).with_for_update()))
                for user_id in {session.user_id for session in sessions}:
                    allowed, _ = _verify_execution_ownership(db, for_live_broker=True,
                        user_id=user_id, device_id=self.config.device_id, fencing_token=self.fencing_token)
                    if not allowed:
                        continue
                    adapter, _ = get_active_kite_adapter(db, user_id)
                    connection = db.get(BrokerConnection, user_id)
                    if not adapter or not connection:
                        continue
                    owned_sessions = {session.id: session for session in sessions if session.user_id == user_id}
                    for result in recover_pending(adapter, connection.account, list(owned_sessions)):
                        session = owned_sessions[result['session_id']]
                        data = json.loads(session.data or '{}')
                        if not result['resolved']:
                            data['entry_cancelled'] = True
                            data['protective_action'] = 'SUBMISSION_RECONCILIATION_REQUIRED'
                        elif result['signal_id'].startswith('strategy:'):
                            is_entry = result['signal_id'].endswith('E')
                            known_id = data.get('broker_order_id' if is_entry else 'exit_order_id')
                            if known_id != result['order_id']:
                                key = 'active_entry_order' if is_entry else 'active_exit_order'
                                if not data.get(key):
                                    data[key] = {'order_id': result['order_id'],
                                        'tag': result['signal_id'].rsplit(':', 1)[-1],
                                        'requested_quantity': result['request']['quantity'],
                                        'filled_quantity': int(data.get('entered', 0)) if is_entry else 0}
                        session.data = json.dumps(data)
                        db.add(Record(user_id=user_id, session_id=session.id, kind='reconciliation',
                            payload=json.dumps({'event': 'ORDER_INTENT_RECOVERY',
                                'resolved': result['resolved'], 'order_id': result.get('order_id')})))
            # Run one recovery cycle with recover=True
            self.recovery_ready = bool(run_once(recover=True))
            log.info("Initial worker recovery step complete")
        except Exception as e:
            self.recovery_ready = False
            self.last_error = 'Startup reconciliation failed; new execution withheld'
            log.warning(f"Startup recovery encountered issue: {e}")

    def stop(self) -> None:
        """Signals the execution loop to terminate."""
        self.agent_state = 'STOPPING'
        self.is_running = False
        self._wake_event.set()

    def _shutdown(self) -> None:
        """Performs clean shutdown and releases cloud execution lease."""
        log.info("Shutting down Matrix Market Execution Agent...")
        self.agent_state = 'STOPPING'
        
        # Stop background feeds
        if self.ws_feed:
            self.ws_feed.stop()
            
        # Release cloud lease so backup/failover machine can resume if needed
        try:
            self.client.release_execution_lease()
            log.info("Execution lease released to cloud platform")
        except Exception as e:
            log.warning(f"Failed to release lease on shutdown: {e}")

        # Stop heartbeat worker and send final STOPPED status
        self.heartbeat.stop()
        self.agent_state = 'STOPPED'
        try:
            self.client.send_heartbeat(
                status='STOPPED',
                active_sessions_count=0,
                broker_connected=False,
                metrics=self._gather_telemetry_metrics(),
            )
        except Exception:
            pass
        log.info("Shutdown complete.")
