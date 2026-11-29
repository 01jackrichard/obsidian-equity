"""Regression tests for security and reliability fixes in local-execution-agent."""
import sys
from pathlib import Path
from unittest.mock import MagicMock
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.connectivity import CloudAgentClient
from agent.heartbeat import HeartbeatWorker


def test_cloud_client_rejects_remote_http():
    with pytest.raises(ValueError, match='HTTPS'):
        CloudAgentClient('http://api.obsidianequity.com', 'dev-1')

    # Localhost HTTP and remote HTTPS are permitted
    local = CloudAgentClient('http://127.0.0.1:8000', 'dev-1')
    assert local.api_origin == 'http://127.0.0.1:8000'
    remote = CloudAgentClient('https://api.obsidianequity.com/', 'dev-1')
    assert remote.api_origin == 'https://api.obsidianequity.com'


def test_heartbeat_triggers_standby_and_revoked_callbacks():
    standby_calls = []
    stop_calls = []

    client = MagicMock()
    client.send_heartbeat.return_value = {
        'acknowledged': True,
        'device_status': 'STANDBY',
        'stop_requested': False,
    }

    hb = HeartbeatWorker(
        client=client,
        interval_seconds=3.0,
        on_standby_callback=lambda: standby_calls.append(True),
        on_stop_requested_callback=lambda: stop_calls.append(True),
    )

    # Run a single iteration of the response handling via _stop_event after 1 call
    def stop_after_call(*args, **kwargs):
        hb._stop_event.set()
        return {'acknowledged': True, 'device_status': 'STANDBY', 'stop_requested': False}

    client.send_heartbeat.side_effect = stop_after_call
    hb._run_loop()
    assert hb.is_active_device is False
    assert standby_calls == [True]
    assert stop_calls == []

    # Now test REVOKED triggers stop callback
    hb2 = HeartbeatWorker(
        client=client,
        interval_seconds=3.0,
        on_standby_callback=lambda: standby_calls.append(True),
        on_stop_requested_callback=lambda: stop_calls.append(True),
    )

    def stop_after_revoked(*args, **kwargs):
        hb2._stop_event.set()
        return {'acknowledged': True, 'device_status': 'REVOKED', 'stop_requested': False}

    client.send_heartbeat.side_effect = stop_after_revoked
    hb2._run_loop()
    assert stop_calls == [True]
