"""Comprehensive system and connectivity diagnostics engine."""
import os
import sys
import logging
from typing import Dict, Any, List, Optional
from pathlib import Path

from .bootstrap import AgentConfig, load_agent_config
from .connectivity import CloudAgentClient
from .device import get_public_ip, get_system_metadata
from .security import dpapi_encrypt, dpapi_decrypt

log = logging.getLogger('execution_agent.health')


class HealthChecker:
    """Performs deep end-to-end diagnostics of the local execution environment."""

    def __init__(self, config: AgentConfig):
        self.config = config
        self.client = CloudAgentClient(
            api_origin=config.api_origin,
            device_id=config.device_id,
            agent_token=config.agent_token,
        )

    def run_all_checks(self) -> Dict[str, Any]:
        """Runs all diagnostic checks and returns structured results."""
        results = {
            'overall_healthy': True,
            'checks': [],
            'device_info': get_system_metadata(),
            'public_ip': None,
        }

        # 1. Python Environment Check
        py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        py_ok = sys.version_info >= (3, 10)
        results['checks'].append({
            'name': 'Python Runtime',
            'status': 'PASS' if py_ok else 'FAIL',
            'details': f"Python {py_ver} ({sys.executable})",
            'remediation': "Install Python 3.11+ if encounters compatibility issues" if not py_ok else None,
        })
        if not py_ok:
            results['overall_healthy'] = False

        # 2. Critical Python Dependencies
        dependencies = ['httpx', 'sqlalchemy', 'psycopg', 'pydantic', 'pydantic_settings', 'cryptography']
        missing_deps = []
        for dep in dependencies:
            try:
                __import__(dep)
            except ImportError:
                missing_deps.append(dep)
        
        dep_ok = len(missing_deps) == 0
        results['checks'].append({
            'name': 'Dependencies',
            'status': 'PASS' if dep_ok else 'FAIL',
            'details': "All core dependencies installed" if dep_ok else f"Missing: {', '.join(missing_deps)}",
            'remediation': "Run 'pip install -r requirements.txt'" if not dep_ok else None,
        })
        if not dep_ok:
            results['overall_healthy'] = False

        # 3. Core Trading Engine Integration
        try:
            from app.worker import run_once
            results['checks'].append({
                'name': 'Core Trading Engine (app.worker)',
                'status': 'PASS',
                'details': 'Core execution worker genuinely linked and verified',
            })
        except Exception as e:
            results['checks'].append({
                'name': 'Core Trading Engine (app.worker)',
                'status': 'FAIL',
                'details': f"Cannot import app.worker: {e}",
                'remediation': "Ensure services/api is accessible relative to agent root",
            })
            results['overall_healthy'] = False

        # 4. Local DPAPI Security Check
        try:
            test_bytes = b"Obsidian-DPAPI-Test-Vector"
            encrypted = dpapi_encrypt(test_bytes)
            decrypted = dpapi_decrypt(encrypted)
            sec_ok = (decrypted == test_bytes)
            results['checks'].append({
                'name': 'Local Credential Protection (DPAPI)',
                'status': 'PASS' if sec_ok else 'FAIL',
                'details': "Windows DPAPI roundtrip encryption verified",
            })
        except Exception as e:
            results['checks'].append({
                'name': 'Local Credential Protection (DPAPI)',
                'status': 'FAIL',
                'details': f"DPAPI error: {e}",
                'remediation': "Ensure user profile is accessible and Crypt32.dll is available",
            })
            results['overall_healthy'] = False

        # 4. Public IPv4 Resolution & Whitelist Check
        public_ip = get_public_ip()
        results['public_ip'] = public_ip
        expected_ip = self.config.whitelisted_public_ip
        ip_is_v4 = bool(public_ip and ':' not in public_ip)
        if expected_ip:
            ip_match = bool(ip_is_v4 and public_ip == expected_ip)
            results['checks'].append({
                'name': 'Dedicated Public IPv4 & Whitelist',
                'status': 'PASS' if ip_match else 'FAIL',
                'details': (
                    f"Detected Public IP {public_ip} matches Kite whitelist {expected_ip}"
                    if ip_match
                    else f"IP mismatch: detected {public_ip or 'Unknown'}, expected Kite whitelist {expected_ip}. Live broker orders will be blocked."
                ),
                'remediation': None if ip_match else "Connect via the whitelisted Airtel static IPv4 connection; do not alter Kite whitelist automatically.",
            })
            if not ip_match:
                results['overall_healthy'] = False
        else:
            results['checks'].append({
                'name': 'Dedicated Public IPv4',
                'status': 'PASS' if ip_is_v4 else 'WARN',
                'details': f"Detected Public IP: {public_ip}" if public_ip else "Unable to resolve public IP",
                'remediation': "Verify internet connection and configure whitelisted_public_ip" if not ip_is_v4 else None,
            })

        # 5. Cloud Platform API Connectivity
        api_ok, api_msg = self.client.test_cloud_api()
        results['checks'].append({
            'name': 'Cloud Platform Connectivity',
            'status': 'PASS' if api_ok else 'FAIL',
            'details': f"{self.config.api_origin} -> {api_msg}",
            'remediation': "Verify CLOUD_API_URL and ensure Railway API service is active" if not api_ok else None,
        })
        if not api_ok:
            results['overall_healthy'] = False

        # 6. Device Pairing Check
        if self.config.is_paired():
            results['checks'].append({
                'name': 'Device Pairing & Registration',
                'status': 'PASS',
                'details': f"Device paired with cloud platform (ID: {self.config.device_id[:12]}...)",
            })
        else:
            results['checks'].append({
                'name': 'Device Pairing & Registration',
                'status': 'WARN',
                'details': "Device is not yet paired with cloud platform",
                'remediation': "Generate pairing token on dashboard and run 'python -m agent.main --pair <token>' or .\\scripts\\configure.ps1",
            })

        # 7. Database Connectivity, TLS, Independent Advisory Lock & Permissions
        if self.config.database_url:
            try:
                from sqlalchemy import create_engine, text
                engine = create_engine(self.config.database_url, pool_pre_ping=True)
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1")).scalar()
                    dialect = engine.dialect.name
                    is_pg = (dialect == 'postgresql')
                    tls_ok = True
                    if is_pg:
                        tls_val = conn.execute(
                            text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
                        ).scalar()
                        tls_ok = bool(tls_val)

                    results['checks'].append({
                        'name': 'Database Connectivity & TLS',
                        'status': 'PASS' if (is_pg and tls_ok) else ('WARN' if not is_pg else 'FAIL'),
                        'details': (
                            f"Connected to PostgreSQL over TLS (ssl={tls_ok})"
                            if is_pg
                            else f"Connected to local {dialect} fallback; production requires Railway PostgreSQL (sslmode=require)"
                        ),
                        'remediation': None if (is_pg and tls_ok) else "Ensure DATABASE_URL uses Railway PostgreSQL with ?sslmode=require",
                    })
                    if is_pg and not tls_ok:
                        results['overall_healthy'] = False

                    if is_pg:
                        # Independent diagnostic lock key (72193699) — separate from live lease lock (72193625)
                        try:
                            lock_val = conn.execute(text("SELECT pg_try_advisory_xact_lock(72193699)")).scalar()
                            results['checks'].append({
                                'name': 'PostgreSQL Advisory Lock',
                                'status': 'PASS' if lock_val else 'WARN',
                                'details': (
                                    "Independent advisory lock acquisition verified"
                                    if lock_val
                                    else "Diagnostic advisory lock contended (database connectivity & permissions unaffected)"
                                ),
                            })
                        except Exception as le:
                            results['checks'].append({
                                'name': 'PostgreSQL Advisory Lock',
                                'status': 'WARN',
                                'details': f"Advisory lock check skipped: {le}",
                            })

                    # Verify required least-privilege table & column permissions
                    perm_errors = []
                    for tbl_sql in (
                        "SELECT COUNT(*) FROM trading_sessions",
                        "SELECT COUNT(*) FROM records",
                        "SELECT COUNT(*) FROM heartbeats",
                        "SELECT COUNT(*) FROM commands",
                        "SELECT id, state, broker_order_id FROM order_intents LIMIT 1",
                        "SELECT id, intent_id FROM order_intent_events LIMIT 1",
                        "SELECT id, disabled, role FROM users LIMIT 1",
                        "SELECT user_id, account, expires FROM broker_connections LIMIT 1",
                    ):
                        try:
                            conn.execute(text(tbl_sql)).fetchone()
                        except Exception as pe:
                            perm_errors.append(str(pe).splitlines()[0])

                    perm_ok = len(perm_errors) == 0
                    results['checks'].append({
                        'name': 'Database Table & Column Permissions',
                        'status': 'PASS' if perm_ok else 'FAIL',
                        'details': (
                            "Verified required table and column permissions"
                            if perm_ok
                            else f"Missing required permissions: {'; '.join(perm_errors[:2])}"
                        ),
                        'remediation': None if perm_ok else "Verify execution_agent least-privilege grants on PostgreSQL",
                    })
                    if not perm_ok:
                        results['overall_healthy'] = False
            except Exception as e:
                results['checks'].append({
                    'name': 'Database Connectivity & TLS',
                    'status': 'FAIL',
                    'details': f"Failed to connect to database: {e}",
                    'remediation': "Verify DATABASE_URL and ensure Railway Postgres is reachable over TLS",
                })
                results['overall_healthy'] = False
        else:
            results['checks'].append({
                'name': 'Database Connectivity & TLS',
                'status': 'FAIL',
                'details': "DATABASE_URL not configured locally",
                'remediation': "Re-run device onboarding to provision credentials securely",
            })
            results['overall_healthy'] = False

        # 7b. Configuration Completeness & Fernet Key Validation
        fkey_ok = False
        if self.config.fernet_key:
            try:
                from cryptography.fernet import Fernet
                for k in self.config.fernet_key.split(','):
                    if k.strip():
                        Fernet(k.strip().encode())
                fkey_ok = True
            except Exception:
                fkey_ok = False
        cfg_ok = bool(self.config.api_origin and self.config.device_id and self.config.agent_token and self.config.database_url and fkey_ok)
        results['checks'].append({
            'name': 'Configuration Completeness',
            'status': 'PASS' if cfg_ok else 'FAIL',
            'details': (
                "All required runtime credentials and encryption key verified"
                if cfg_ok
                else "Incomplete local configuration (missing or invalid encryption key / pairing / DB URL)"
            ),
            'remediation': None if cfg_ok else "Re-run onboarding or Retry from the Devices dashboard",
        })
        if not cfg_ok:
            results['overall_healthy'] = False

        # 8. Zerodha Kite API Key Check
        if self.config.kite_api_key:
            results['checks'].append({
                'name': 'Zerodha Kite API Configuration',
                'status': 'PASS',
                'details': f"Kite API Key present ({self.config.kite_api_key[:4]}****)",
            })
        else:
            results['checks'].append({
                'name': 'Zerodha Kite API Configuration',
                'status': 'INFO',
                'details': "Kite API Key not configured locally (will be retrieved from Cloud DB if user connected)",
            })

        # 9. Windows Task Scheduler Check
        try:
            import subprocess
            proc = subprocess.run(
                ['schtasks.exe', '/Query', '/TN', 'MatrixMarketExecutionAgent'],
                capture_output=True,
                text=True,
                timeout=5,
            )
            task_ok = (proc.returncode == 0)
            results['checks'].append({
                'name': 'Windows Task Scheduler',
                'status': 'PASS' if task_ok else 'WARN',
                'details': (
                    "Scheduled task 'MatrixMarketExecutionAgent' is registered"
                    if task_ok
                    else "Scheduled task 'MatrixMarketExecutionAgent' is not registered"
                ),
                'remediation': None if task_ok else "Run .\\scripts\\schedule-task.ps1",
            })
        except Exception as e:
            results['checks'].append({
                'name': 'Windows Task Scheduler',
                'status': 'WARN',
                'details': f"Could not query Task Scheduler: {e}",
            })

        return results

    def print_diagnostics(self) -> bool:
        """Runs checks and prints formatted CLI diagnostic report."""
        report = self.run_all_checks()
        print("\n" + "=" * 65)
        print(" MATRIX MARKET LOCAL EXECUTION AGENT - DIAGNOSTIC REPORT")
        print("=" * 65)
        print(f"Device Name: {self.config.device_name}")
        print(f"Device ID:   {self.config.device_id}")
        print(f"Public IPv4: {report.get('public_ip') or 'Unknown'}")
        print(f"API Target:  {self.config.api_origin}")
        print("-" * 65)
        
        for chk in report['checks']:
            tag = f"[{chk['status']}]"
            print(f"{tag:<8} {chk['name']}")
            print(f"         {chk['details']}")
            if chk.get('remediation'):
                print(f"         -> Action: {chk['remediation']}")
                
        print("-" * 65)
        if report['overall_healthy']:
            print("STATUS: ALL CRITICAL SYSTEMS HEALTHY [READY]")
        else:
            print("STATUS: ONE OR MORE CRITICAL CHECKS FAILED [ACTION REQUIRED]")
        print("=" * 65 + "\n")
        return report['overall_healthy']
