"""Outbound authenticated HTTPS client for Railway Cloud Platform."""
import logging
import threading
from typing import Dict, Any, Optional
from urllib.parse import urlsplit
import httpx

log = logging.getLogger('execution_agent.connectivity')


class CloudAgentClient:
    """Client for communicating with the central Railway FastAPI backend."""

    def __init__(self, api_origin: str, device_id: str, agent_token: Optional[str] = None):
        cleaned = api_origin.rstrip('/')
        parsed = urlsplit(cleaned)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
            raise ValueError('api_origin must be a valid HTTP(S) URL')
        if parsed.hostname not in {'localhost', '127.0.0.1', '::1', 'testserver'} and parsed.scheme != 'https':
            raise ValueError('Remote Cloud API origins must use HTTPS')
        self.api_origin = cleaned
        self.device_id = device_id
        self.agent_token = agent_token
        self.timeout = 8.0
        self._http: Optional[httpx.Client] = None
        self._http_lock = threading.Lock()

    def _get_http_client(self) -> httpx.Client:
        with self._http_lock:
            if self._http is None or self._http.is_closed:
                self._http = httpx.Client(
                    timeout=self.timeout,
                    follow_redirects=False,
                    limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
                )
            return self._http

    def close(self) -> None:
        with self._http_lock:
            if self._http is not None and not self._http.is_closed:
                try:
                    self._http.close()
                except Exception:
                    pass
                self._http = None

    def _headers(self) -> Dict[str, str]:
        headers = {
            'Content-Type': 'application/json',
            'User-Agent': f'Obsidian-ExecutionAgent/1.0.0 ({self.device_id[:8]})',
        }
        if self.agent_token:
            headers['X-Agent-Token'] = self.agent_token
        return headers

    def test_cloud_api(self) -> tuple[bool, str]:
        """Tests connectivity and health of the central cloud API."""
        url = f"{self.api_origin}/api/health"
        try:
            res = self._get_http_client().get(url)
            if res.status_code == 200:
                payload = res.json()
                if not isinstance(payload, dict) or payload.get('database') != 'ok':
                    return False, "Cloud API responded but database health is unverified"
                return True, "Cloud API and database reachable; live execution readiness requires separate verification"
            return False, f"Cloud API returned status {res.status_code}: {res.text}"
        except Exception as e:
            return False, f"Connection to Cloud API failed: {e}"

    def pair_device(
        self,
        pairing_token: str,
        device_name: str,
        public_ip: Optional[str],
        os_info: Optional[str],
        enrollment_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Pairs this machine with the cloud platform using a single-use token."""
        url = f"{self.api_origin}/api/agent/register"
        payload = {
            'pairing_token': pairing_token,
            'device_id': self.device_id,
            'device_name': device_name,
            'agent_version': '1.0.0',
            'public_ip': public_ip,
            'os_info': os_info,
        }
        if enrollment_id:
            payload['enrollment_id'] = enrollment_id
        res = self._get_http_client().post(url, json=payload)
        if res.status_code == 200:
            data = res.json()
            self.agent_token = data.get('agent_token')
            return data
        raise RuntimeError(f"Pairing failed ({res.status_code}): {res.text}")

    def send_heartbeat(
        self,
        status: str = 'ONLINE',
        public_ip: Optional[str] = None,
        active_sessions_count: int = 0,
        broker_connected: bool = False,
        metrics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Sends periodic health telemetry to the cloud platform."""
        url = f"{self.api_origin}/api/agent/heartbeat"
        payload = {
            'device_id': self.device_id,
            'status': status,
            'agent_version': '1.0.0',
            'public_ip': public_ip,
            'active_sessions_count': active_sessions_count,
            'broker_connected': broker_connected,
            'metrics': metrics or {},
        }
        res = self._get_http_client().post(url, json=payload, headers=self._headers())
        if res.status_code == 200:
            return res.json()
        raise RuntimeError(f"Heartbeat rejected ({res.status_code}): {res.text}")

    def acquire_execution_lease(self) -> Dict[str, Any]:
        """Requests or renews the exclusive 30-second execution lease."""
        url = f"{self.api_origin}/api/agent/lease/acquire"
        payload = {'device_id': self.device_id}
        res = self._get_http_client().post(url, json=payload, headers=self._headers())
        if res.status_code == 200:
            return res.json()
        raise RuntimeError(f"Lease acquisition failed ({res.status_code}): {res.text}")

    def release_execution_lease(self) -> Dict[str, Any]:
        """Releases the execution lease on shutdown so another machine can trade."""
        url = f"{self.api_origin}/api/agent/lease/release"
        payload = {'device_id': self.device_id}
        try:
            res = self._get_http_client().post(url, json=payload, headers=self._headers(), timeout=4.0)
            if res.status_code == 200:
                return res.json()
        except Exception as e:
            log.warning(f"Could not release execution lease during shutdown: {e}")
        return {'released': False}

    def report_enrollment_progress(
        self,
        enrollment_id: str,
        *,
        stage: Optional[str] = None,
        steps: Optional[Dict[str, str]] = None,
        diagnostics: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        completed: bool = False,
        enrollment_token: Optional[str] = None,
    ) -> None:
        """Reports real-time onboarding progress to the Cloud API without exposing secrets."""
        if not enrollment_id:
            return
        url = f"{self.api_origin}/api/agent/enrollments/{enrollment_id}/progress"
        headers = self._headers()
        if enrollment_token:
            headers['X-Enrollment-Token'] = enrollment_token
        payload: Dict[str, Any] = {
            'device_id': self.device_id,
            'completed': completed,
        }
        if stage:
            payload['stage'] = stage
        if steps:
            payload['steps'] = steps
        if diagnostics:
            payload['diagnostics'] = diagnostics
        if error is not None:
            payload['error'] = error
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=False) as client:
                client.post(url, json=payload, headers=headers)
        except Exception as e:
            log.debug(f"Could not report enrollment progress: {e}")
