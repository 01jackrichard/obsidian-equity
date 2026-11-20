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
        self.lease_expires_at = 0.0
        self.last_lease_attempt = 0.0
        
        self.total_ticks = 0
        self.successful_ticks = 0
        self.failed_ticks = 0
        self.active_sessions_count = 0
        self.start_time = 0.0
        
        # Optional WebSocket feed & GTT manager
        self.ws_feed: Optional[KiteWebSocketFeed] = None
        self.gtt_manager: Optional[GTTOrderManager] = None
        
        # Heartbeat worker
        self.heartbeat = HeartbeatWorker(
            client=self.client,
            interval_seconds=config.heartbeat_interval_seconds,
            get_metrics_callback=self._gather_telemetry_metrics,
            on_standby_callback=self._handle_cloud_standby,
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
            'agent_status': 'ACTIVE' if self.has_lease else 'STANDBY',
            'active_sessions_count': self.active_sessions_count,
            'broker_connected': bool(self.ws_feed and self.ws_feed.is_connected),
            'use_websocket': self.config.use_websocket,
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
            res = self.client.acquire_execution_lease()
            if res.get('acquired') or (res.get('status') == 'ACTIVE' and res.get('is_fenced_leader')):
                self.has_lease = True
                exp_str = res.get('expires_at')
                if exp_str:
                    try:
                        from datetime import datetime
                        exp_dt = datetime.fromisoformat(exp_str)
                        self.lease_expires_at = exp_dt.timestamp()
                    except Exception:
                        self.lease_expires_at = now + float(res.get('lease_duration_seconds', 30.0))
                else:
                    self.lease_expires_at = now + float(res.get('lease_duration_seconds', 30.0))
                return True
            else:
                if self.has_lease:
                    log.warning(f"Execution lease lost: {res.get('reason') or res.get('message')}")
                self.has_lease = False
                return False
        except Exception as e:
            if self.has_lease:
                log.warning(f"Could not renew execution lease: {e}")
            if now >= self.lease_expires_at:
                self.has_lease = False
            return self.has_lease

    def start(self) -> None:
        """Starts the local trading execution engine."""
        self._setup_signal_handlers()
        self.is_running = True
        self.start_time = time.time()
        import os
        os.environ['AGENT_DEVICE_ID'] = self.config.device_id
        if self.config.database_url:
            os.environ['DATABASE_URL'] = self.config.database_url
            try:
                import app.db
                from sqlalchemy import create_engine
                is_sqlite = self.config.database_url.startswith('sqlite')
                new_engine = create_engine(
                    self.config.database_url,
                    pool_pre_ping=True,
                    connect_args={'check_same_thread': False} if is_sqlite else {},
                )
                app.db.engine = new_engine
                app.db.SessionLocal.configure(bind=new_engine)
                log.info(f"ExecutionManager bound app.db to configured DATABASE_URL")
            except Exception as e:
                log.warning(f"Could not bind app.db to configured DATABASE_URL: {e}")
        log.info(f"Starting Matrix Market Execution Agent on {self.config.device_name} (ID: {self.config.device_id[:12]}...)")

        # 1. Start background heartbeat
        self.heartbeat.start()

        # 2. Acquire initial execution lease
        self._ensure_lease()

        # 2. Setup WebSocket feed if API credentials exist
        if self.config.use_websocket and self.config.kite_api_key and self.config.kite_api_secret:
            try:
                self.ws_feed = KiteWebSocketFeed(self.config.kite_api_key, self.config.kite_api_secret)
                self.ws_feed.start()
                try:
                    from app.market_feed import set_websocket_feed
                    set_websocket_feed(self.ws_feed)
                    log.info("Registered KiteWebSocketFeed with app.market_feed")
                except ImportError:
                    pass
            except Exception as e:
                log.warning(f"Could not initialize WebSocket feed: {e}")

        # 3. Setup GTT manager
        if self.config.use_gtt_safety and self.config.kite_api_key and self.config.kite_api_secret:
            try:
                self.gtt_manager = GTTOrderManager(self.config.kite_api_key, self.config.kite_api_secret)
            except Exception as e:
                log.warning(f"Could not initialize GTT manager: {e}")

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
            log.debug("No active execution lease; standing by...")
            return

        # Execute trading cycle
        try:
            # Import worker run_once
            from app.worker import run_once
            ran = run_once(recover=False)
            if ran:
                self.successful_ticks += 1
            else:
                # Advisory lock was held by another transaction
                pass
        except ImportError as e:
            self.failed_ticks += 1
            log.error(f"Cannot import core trading engine (app.worker): {e}")
        except Exception as e:
            self.failed_ticks += 1
            log.error(f"Error executing trading worker tick: {e}")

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
        self.is_running = False

    def _shutdown(self) -> None:
        """Performs clean shutdown and releases cloud execution lease."""
        log.info("Shutting down Matrix Market Execution Agent...")
        
        # Stop background feeds
        if self.ws_feed:
            self.ws_feed.stop()
            
        # Release cloud lease so backup/failover machine can resume if needed
        try:
            self.client.release_execution_lease()
            log.info("Execution lease released to cloud platform")
        except Exception as e:
            log.warning(f"Failed to release lease on shutdown: {e}")

        # Stop heartbeat worker
        self.heartbeat.stop()
        log.info("Shutdown complete.")
