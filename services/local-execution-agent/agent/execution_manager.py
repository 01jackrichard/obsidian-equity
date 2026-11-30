"""Central Execution Manager orchestrating the trading loop, cloud leases, and broker feeds."""
import sys
import time
import signal
import logging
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
                from app.db import SessionLocal, BrokerConnection
                from app.brokers import decrypt
                from app.market_feed import get_kite_app_config
                from sqlalchemy import select
                access_token = None
                ws_api_key = self.config.kite_api_key
                with SessionLocal() as db:
                    conn = db.scalar(select(BrokerConnection).limit(1))
                    if conn and conn.encrypted_token:
                        access_token = decrypt(conn.encrypted_token)
                        if not ws_api_key:
                            ws_api_key = (get_kite_app_config(db, conn.user_id) or {}).get('api_key')
                if access_token and ws_api_key:
                    self.ws_feed = KiteWebSocketFeed(ws_api_key, access_token)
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
            try:
                self._execute_tick()
            except Exception as e:
                log.exception(f"Unexpected error in execution tick: {e}")
                self.failed_ticks += 1

            time.sleep(self.config.poll_interval_seconds)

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

        # Execute queued Direct DMA orders (from dashboard Instant Live Order Execution)
        self._process_direct_orders()

        # Execute trading cycle
        try:
            # Import worker run_once
            from app.worker import run_once, TERMINAL
            from app.db import SessionLocal, TradingSession
            from sqlalchemy import select, func
            ran = run_once(recover=False)
            if ran:
                self.successful_ticks += 1
            self._process_kill_switch_broker()
            with SessionLocal() as db:
                active_cnt = int(
                    db.scalar(
                        select(func.count(TradingSession.id))
                        .where(TradingSession.state.not_in(TERMINAL))
                    ) or 0
                )
                self.active_sessions_count = active_cnt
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
            from app.db import SessionLocal, Command, Record
            from app.market_feed import get_active_kite_adapter
        except ImportError:
            return

        try:
            with SessionLocal() as db:
                cmds = list(
                    db.scalars(
                        select(Command)
                        .where(Command.kind == 'direct_order', Command.done == False)  # noqa: E712
                    )
                )
                for cmd in cmds:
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
                        if created_at:
                            from datetime import datetime, timezone
                            age_sec = (datetime.now(timezone.utc) - datetime.fromisoformat(created_at)).total_seconds()
                            if age_sec > 20.0:
                                raise RuntimeError('Direct order request expired (>20s). Please submit again.')
                        whitelisted_ip = os.getenv('AGENT_WHITELISTED_IP')
                        current_ip = os.getenv('AGENT_PUBLIC_IP')
                        if whitelisted_ip and current_ip != whitelisted_ip:
                            raise RuntimeError(
                                f"Outbound public IPv4 mismatch (detected={current_ip or 'Unknown'}, whitelisted={whitelisted_ip})."
                            )
                        adapter, conn = get_active_kite_adapter(db, cmd.user_id)
                        if not adapter or not conn:
                            raise RuntimeError('Active Zerodha Kite session expired or not connected.')
                        resp = adapter.place_order(**order_params)
                        order_id = str(resp.get('order_id') if isinstance(resp, dict) else resp or '')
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
                            payload=json.dumps({'ok': False, 'error': str(oe)}),
                        ))
                if cmds:
                    db.commit()
        except Exception as e:
            log.warning(f"Error processing direct orders: {e}")

    def _process_kill_switch_broker(self) -> None:
        """Cancels open Zerodha orders and squares off any remaining open broker positions on kill switch."""
        import json
        import os
        from decimal import Decimal
        try:
            from sqlalchemy import select
            from app.db import SessionLocal, Command, Record, TradingSession
            from app.market_feed import get_active_kite_adapter
        except ImportError:
            return

        try:
            with SessionLocal() as db:
                cmds = list(
                    db.scalars(
                        select(Command)
                        .where(Command.kind == 'kill_switch_broker', Command.done == False)  # noqa: E712
                    )
                )
                for cmd in cmds:
                    cmd.done = True
                    db.flush()
                    try:
                        whitelisted_ip = os.getenv('AGENT_WHITELISTED_IP')
                        current_ip = os.getenv('AGENT_PUBLIC_IP')
                        if whitelisted_ip and current_ip != whitelisted_ip:
                            raise RuntimeError(
                                f"Outbound public IPv4 mismatch (detected={current_ip or 'Unknown'}, whitelisted={whitelisted_ip})."
                            )
                        adapter, conn = get_active_kite_adapter(db, cmd.user_id)
                        if not adapter or not conn:
                            raise RuntimeError('Active Zerodha Kite session expired or not connected.')

                        cancelled = 0
                        for o in (adapter.orders() or []):
                            st = str(o.get('status', '')).upper()
                            if st in {'OPEN', 'TRIGGER PENDING', 'PUT ORDER REQ RECEIVED', 'VALIDATION PENDING', 'OPEN PENDING', 'MODIFY PENDING'}:
                                try:
                                    adapter.cancel_order(
                                        live_confirmed=True,
                                        variety=o.get('variety') or 'regular',
                                        order_id=str(o.get('order_id')),
                                    )
                                    cancelled += 1
                                except Exception as ce:
                                    log.warning(f"Kill-switch cancel_order failed for {o.get('order_id')}: {ce}")

                        # Avoid double-exiting symbols currently being exited by a TradingSession
                        exiting_syms = set()
                        for s in db.scalars(
                            select(TradingSession).where(
                                TradingSession.user_id == cmd.user_id,
                                TradingSession.state.in_(['EXITING', 'RECONCILING']),
                            )
                        ):
                            try:
                                scfg = json.loads(s.snapshot or '{}')
                                if scfg.get('symbol'):
                                    exiting_syms.add(str(scfg['symbol']).upper())
                            except Exception:
                                pass

                        squared_off = []
                        errors = []
                        pos_data = adapter.positions() or {}
                        net_positions = pos_data.get('net', []) if isinstance(pos_data, dict) else []
                        for pos in net_positions:
                            qty = int(pos.get('quantity', 0) or 0)
                            if qty == 0:
                                continue
                            exch = str(pos.get('exchange') or 'NSE').upper()
                            tsym = str(pos.get('tradingsymbol') or '').upper()
                            if not tsym or tsym in exiting_syms:
                                continue
                            side = 'SELL' if qty > 0 else 'BUY'
                            abs_qty = abs(qty)
                            product = str(pos.get('product') or 'MIS').upper()
                            is_opt = exch in {'NFO', 'BFO', 'MCX'} and tsym.endswith(('CE', 'PE'))
                            order_kw = {
                                'live_confirmed': True,
                                'variety': 'regular',
                                'exchange': exch,
                                'tradingsymbol': tsym,
                                'transaction_type': side,
                                'quantity': abs_qty,
                                'product': product,
                                'validity': 'DAY',
                                'tag': 'OEKILLSW',
                            }
                            try:
                                if is_opt:
                                    tick = Decimal('0.05')
                                    q_res = adapter.ltp([f"{exch}:{tsym}"]) or {}
                                    ltp_raw = (q_res.get(f"{exch}:{tsym}") or {}).get('last_price') or pos.get('last_price') or 0
                                    ltp_val = Decimal(str(ltp_raw))
                                    if ltp_val <= 0:
                                        raise RuntimeError(f"Cannot determine LTP for option {tsym}")
                                    buf = max(Decimal('2.0'), ltp_val * Decimal('0.05'))
                                    lim = (ltp_val + buf) if side == 'BUY' else max(tick, ltp_val - buf)
                                    lim = (lim / tick).quantize(Decimal('1')) * tick
                                    order_kw['order_type'] = 'LIMIT'
                                    order_kw['price'] = str(lim)
                                else:
                                    order_kw['order_type'] = 'MARKET'
                                    order_kw['market_protection'] = '-1'
                                resp = adapter.place_order(**order_kw)
                                squared_off.append({
                                    'tradingsymbol': tsym,
                                    'exchange': exch,
                                    'side': side,
                                    'quantity': abs_qty,
                                    'order_id': str(resp.get('order_id') if isinstance(resp, dict) else resp or ''),
                                })
                            except Exception as pe:
                                errors.append(f"{tsym}: {pe}")

                        db.add(Record(
                            user_id=cmd.user_id,
                            session_id=cmd.session_id,
                            kind='kill_switch_res',
                            payload=json.dumps({
                                'ok': True,
                                'cancelled_orders': cancelled,
                                'squared_off': squared_off,
                                'errors': errors,
                            }),
                        ))
                    except Exception as ke:
                        db.add(Record(
                            user_id=cmd.user_id,
                            session_id=cmd.session_id,
                            kind='kill_switch_res',
                            payload=json.dumps({'ok': False, 'error': str(ke)}),
                        ))
                if cmds:
                    db.commit()
        except Exception as e:
            log.warning(f"Error processing kill-switch broker orders: {e}")

    def _run_startup_recovery(self) -> None:
        """Executes broker recovery on startup."""
        log.info("Running broker crash-recovery and order reconciliation check...")
        try:
            from app.db import SessionLocal
            from app.worker import run_once
            # Run one recovery cycle with recover=True
            run_once(recover=True)
            log.info("Initial worker recovery step complete")
        except Exception as e:
            log.warning(f"Startup recovery encountered issue: {e}")

    def stop(self) -> None:
        """Signals the execution loop to terminate."""
        self.agent_state = 'STOPPING'
        self.is_running = False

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
