"""Unit tests for Local Execution Agent automated onboarding, diagnostics, and rollback."""
import io
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from cryptography.fernet import Fernet

from agent.bootstrap import AgentConfig
from agent.health import HealthChecker
from agent.main import run_onboarding
from agent.security import load_secure_credentials, save_secure_credentials


def _make_config(tmp_dir: Path) -> AgentConfig:
    cfg_dir = tmp_dir / 'config'
    logs_dir = tmp_dir / 'logs'
    cfg_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    return AgentConfig(
        base_dir=tmp_dir,
        config_dir=cfg_dir,
        logs_dir=logs_dir,
        device_id='test-node-design-1',
        device_name='Node-Design',
        api_origin='https://web-production-dd552f1c.up.railway.app',
    )


def test_advisory_lock_warn_does_not_fail_db_connectivity():
    """Advisory lock contention must report WARN without failing Database Connectivity & TLS."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg = _make_config(Path(tmp))
        cfg.agent_token = 'tok-123'
        cfg.database_url = 'postgresql+psycopg://execution_agent:pw@maglev.proxy.rlwy.net:48269/railway?sslmode=require'
        cfg.fernet_key = Fernet.generate_key().decode()

        class FakeConn:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def execute(self, stmt):
                sql = str(stmt)
                if 'pg_stat_ssl' in sql:
                    return SimpleNamespace(scalar=lambda: True)
                if 'pg_try_advisory_xact_lock' in sql:
                    return SimpleNamespace(scalar=lambda: False)  # contended!
                if 'SELECT 1' in sql:
                    return SimpleNamespace(scalar=lambda: 1)
                return SimpleNamespace(fetchone=lambda: (1,))

        fake_engine = SimpleNamespace(
            dialect=SimpleNamespace(name='postgresql'),
            connect=lambda: FakeConn(),
        )
        with patch('sqlalchemy.create_engine', return_value=fake_engine), \
             patch('agent.health.get_public_ip', return_value='136.185.14.223'), \
             patch('agent.health.CloudAgentClient.test_cloud_api', return_value=(True, 'OK')):
            report = HealthChecker(cfg).run_all_checks()

        checks = {c['name']: c for c in report['checks']}
        assert checks['Database Connectivity & TLS']['status'] == 'PASS'
        assert checks['PostgreSQL Advisory Lock']['status'] == 'WARN'
        assert checks['Database Table & Column Permissions']['status'] == 'PASS'
        assert report['overall_healthy'] is True


def test_missing_dependencies_detected_in_health_checker():
    """Scenario 6: Missing dependency triggers FAIL and overall_healthy=False."""
    with tempfile.TemporaryDirectory() as tmp:
        cfg = _make_config(Path(tmp))
        real_import = __import__

        def fake_import(name, *args, **kwargs):
            if name == 'psycopg':
                raise ImportError("No module named 'psycopg'")
            return real_import(name, *args, **kwargs)

        with patch('builtins.__import__', side_effect=fake_import), \
             patch('agent.health.get_public_ip', return_value='136.185.14.223'), \
             patch('agent.health.CloudAgentClient.test_cloud_api', return_value=(True, 'OK')):
            report = HealthChecker(cfg).run_all_checks()

        dep_chk = next(c for c in report['checks'] if c['name'] == 'Dependencies')
        assert dep_chk['status'] == 'FAIL'
        assert 'psycopg' in dep_chk['details']
        assert report['overall_healthy'] is False


def test_onboarding_db_failure_and_network_rollback_then_retry():
    """Scenarios 4, 5 & 7: DB/network failure rolls back partial credentials, then retry succeeds."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        cfg = _make_config(tmp_path)
        save_secure_credentials(cfg.config_dir, {'agent_token': 'prior-token'})

        args = SimpleNamespace(
            enrollment_id='enr-1',
            api_url='https://web-production-dd552f1c.up.railway.app',
            device_name='Node-Design',
        )
        fkey = Fernet.generate_key().decode()

        # 1. Database connection failure -> must roll back to 'prior-token'
        with patch.object(sys, 'stdin', io.StringIO('enr-token-1')), \
             patch('agent.main.get_public_ip', return_value='136.185.14.223'), \
             patch('agent.main.CloudAgentClient.pair_device', return_value={
                 'agent_token': 'new-token-should-rollback',
                 'provisioned_credentials': {
                     'database_url': 'postgresql+psycopg://execution_agent:pw@bad-host:48269/railway?sslmode=require',
                     'fernet_key': fkey,
                 },
             }), \
             patch('agent.main.CloudAgentClient.report_enrollment_progress'), \
             patch('agent.main.HealthChecker.run_all_checks', return_value={
                 'overall_healthy': False,
                 'checks': [{'name': 'Database Connectivity & TLS', 'status': 'FAIL', 'details': 'Connection refused'}],
             }):
            rc = run_onboarding(cfg, args)

        assert rc == 1
        restored = load_secure_credentials(cfg.config_dir)
        assert restored == {'agent_token': 'prior-token'}
        assert not (tmp_path / '.env').exists()

        # 2. Network interruption during pairing -> must roll back cleanly
        with patch.object(sys, 'stdin', io.StringIO('enr-token-1')), \
             patch('agent.main.get_public_ip', return_value='136.185.14.223'), \
             patch('agent.main.CloudAgentClient.pair_device', side_effect=RuntimeError('Network timeout')), \
             patch('agent.main.CloudAgentClient.report_enrollment_progress'):
            rc_net = run_onboarding(cfg, args)

        assert rc_net == 1
        assert load_secure_credentials(cfg.config_dir) == {'agent_token': 'prior-token'}

        # 3. Retry succeeds -> saves DPAPI creds, paper-only .env, and sends idle heartbeat
        with patch.object(sys, 'stdin', io.StringIO('enr-token-2')), \
             patch('agent.main.get_public_ip', return_value='136.185.14.223'), \
             patch('agent.main.CloudAgentClient.pair_device', return_value={
                 'agent_token': 'final-agent-token',
                 'provisioned_credentials': {
                     'database_url': 'postgresql+psycopg://execution_agent:pw@maglev.proxy.rlwy.net:48269/railway?sslmode=require',
                     'fernet_key': fkey,
                 },
             }), \
             patch('agent.main.CloudAgentClient.send_heartbeat') as mock_hb, \
             patch('agent.main.CloudAgentClient.report_enrollment_progress'), \
             patch('agent.main.HealthChecker.run_all_checks', return_value={
                 'overall_healthy': True,
                 'checks': [{'name': 'Database Connectivity & TLS', 'status': 'PASS', 'details': 'OK'}],
             }):
            rc_ok = run_onboarding(cfg, args)

        assert rc_ok == 0
        mock_hb.assert_called_once()
        saved = load_secure_credentials(cfg.config_dir)
        assert saved['agent_token'] == 'final-agent-token'
        assert saved['fernet_key'] == fkey
        env_text = (tmp_path / '.env').read_text(encoding='utf-8')
        assert 'LIVE_TRADING_ENABLED=false' in env_text
        assert 'LIVE_FO_ENABLED=false' in env_text
        assert 'EXTERNAL_USER_LIVE_TRADING_ENABLED=false' in env_text
