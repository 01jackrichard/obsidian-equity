"""Connect a paired device without importing or starting the trading engine."""
import ipaddress
import logging
import threading
import time

from .connectivity import CloudAgentClient
from .device import get_public_ip

log = logging.getLogger('execution_agent.connection_monitor')


def monitor(config, stop=None, client=None, resolve_ip=get_public_ip):
    if not config.is_paired():
        raise RuntimeError('Device must be paired before connecting')
    stop = stop or threading.Event()
    client = client or CloudAgentClient(config.api_origin, config.device_id, config.agent_token)
    public_ip = None
    next_ip_check = 0.0
    while not stop.is_set():
        try:
            if time.monotonic() >= next_ip_check:
                candidate = resolve_ip()
                try:
                    parsed = ipaddress.ip_address(candidate or '')
                    public_ip = str(parsed) if parsed.version == 4 and parsed.is_global else None
                except ValueError:
                    public_ip = None
                next_ip_check = time.monotonic() + 60
            # Do not let the server substitute its private proxy address.
            result = client.send_heartbeat(
                status='CONNECTED', public_ip=public_ip or 'Unknown', broker_connected=False,
                metrics={'connection_only': True, 'execution_enabled': False,
                         'database_status': 'UNVERIFIED',
                         'ip_verified': bool(public_ip),
                         'configured_ip_match': bool(public_ip and public_ip == config.whitelisted_public_ip)},
            )
            if not result.get('acknowledged'):
                raise RuntimeError('Cloud did not acknowledge device heartbeat')
            log.info('Connection-only heartbeat acknowledged; trading engine disabled')
            if result.get('stop_requested'):
                stop.set()
        except Exception as exc:
            log.warning('Connection-only heartbeat failed (%s)', type(exc).__name__)
        stop.wait(max(1.0, config.heartbeat_interval_seconds))
    client.send_heartbeat(status='STOPPED', public_ip=public_ip or 'Unknown',
                          metrics={'connection_only': True, 'execution_enabled': False})
