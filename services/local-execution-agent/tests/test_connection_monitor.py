import threading
from types import SimpleNamespace

from agent.connection_monitor import monitor


def test_connect_only_never_acquires_lease_or_accesses_broker():
    calls = []
    class Client:
        def send_heartbeat(self, **kwargs):
            calls.append(kwargs)
            return {'acknowledged': True, 'stop_requested': True}
    config = SimpleNamespace(is_paired=lambda: True, heartbeat_interval_seconds=1,
                             whitelisted_public_ip='1.1.1.1')
    monitor(config, stop=threading.Event(), client=Client(), resolve_ip=lambda: '10.1.2.3')
    assert [call['status'] for call in calls] == ['CONNECTED', 'STOPPED']
    assert calls[0]['public_ip'] == 'Unknown'
    assert calls[0]['metrics']['execution_enabled'] is False
    assert calls[0]['broker_connected'] is False
