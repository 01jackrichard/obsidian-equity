"""Background heartbeat manager for continuous health reporting to Railway Cloud."""
import time
import logging
import threading
from typing import Optional, Dict, Any, Callable

from .connectivity import CloudAgentClient
from .device import get_public_ip

log = logging.getLogger('execution_agent.heartbeat')


class HeartbeatWorker:
    """Spawns and manages a background daemon thread that periodically reports health."""

    def __init__(
        self,
        client: CloudAgentClient,
        interval_seconds: float = 10.0,
        get_metrics_callback: Optional[Callable[[], Dict[str, Any]]] = None,
        on_standby_callback: Optional[Callable[[], None]] = None,
        on_stop_requested_callback: Optional[Callable[[], None]] = None,
    ):
        self.client = client
        self.interval = max(3.0, interval_seconds)
        self.get_metrics_callback = get_metrics_callback
        self.on_standby_callback = on_standby_callback
        self.on_stop_requested_callback = on_stop_requested_callback
        
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        
        self.last_heartbeat_time: float = 0.0
        self.last_heartbeat_success: bool = False
        self.last_heartbeat_error: Optional[str] = None
        self.is_active_device: bool = True
        self.public_ip: Optional[str] = None

    def start(self) -> None:
        """Starts the heartbeat thread."""
        if self._thread and self._thread.is_alive():
            log.warning("Heartbeat thread already running")
            return
            
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="AgentHeartbeatThread", daemon=True)
        self._thread.start()
        log.info(f"Heartbeat thread started (interval={self.interval}s)")

    def stop(self) -> None:
        """Signals the heartbeat thread to stop and joins it."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
            log.info("Heartbeat thread stopped")

    def _run_loop(self) -> None:
        # Cache public IP on start
        try:
            self.public_ip = get_public_ip()
        except Exception:
            self.public_ip = None

        ip_refresh_counter = 0

        while not self._stop_event.is_set():
            # Refresh public IP every 60 cycles (~10 minutes)
            ip_refresh_counter += 1
            if ip_refresh_counter >= 60:
                ip_refresh_counter = 0
                try:
                    self.public_ip = get_public_ip()
                except Exception:
                    pass

            metrics = {}
            if self.get_metrics_callback:
                try:
                    metrics = self.get_metrics_callback()
                except Exception as e:
                    log.warning(f"Failed to gather agent metrics: {e}")

            active_sessions = metrics.get('active_sessions_count', 0)
            broker_connected = metrics.get('broker_connected', False)
            status = metrics.get('agent_status', 'ONLINE')

            try:
                res = self.client.send_heartbeat(
                    status=status,
                    public_ip=self.public_ip,
                    active_sessions_count=active_sessions,
                    broker_connected=broker_connected,
                    metrics=metrics,
                )
                self.last_heartbeat_time = time.time()
                self.last_heartbeat_success = True
                self.last_heartbeat_error = None

                if res.get('stop_requested') and self.on_stop_requested_callback:
                    log.info("Cloud platform requested safe agent stop.")
                    self.on_stop_requested_callback()
                
                device_status = str(res.get('device_status') or 'ACTIVE').upper()
                self.is_active_device = (device_status == 'ACTIVE')
                if device_status == 'REVOKED' and self.on_stop_requested_callback:
                    log.error("Cloud platform reports device is REVOKED. Stopping agent.")
                    self.on_stop_requested_callback()
                elif not self.is_active_device and self.on_standby_callback:
                    log.warning(f"Cloud notified device status is {device_status}")
                    self.on_standby_callback()

            except Exception as e:
                self.last_heartbeat_success = False
                self.last_heartbeat_error = str(e)
                log.warning(f"Heartbeat failed: {e}")

            # Sleep in small increments for responsive shutdown
            slept = 0.0
            while slept < self.interval and not self._stop_event.is_set():
                time.sleep(0.5)
                slept += 0.5
