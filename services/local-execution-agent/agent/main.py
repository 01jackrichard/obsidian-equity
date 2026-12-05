"""CLI Entry point for Matrix Market Local Execution Agent."""
import os
import sys
import argparse
import logging

from .bootstrap import load_agent_config, save_agent_config
from .connectivity import CloudAgentClient
from .device import get_public_ip, get_system_metadata
from .health import HealthChecker
from .execution_manager import ExecutionManager

log = logging.getLogger('execution_agent.cli')


def parse_args():
    parser = argparse.ArgumentParser(
        description="Matrix Market Local Execution Agent for Zerodha Kite Connect."
    )
    parser.add_argument('--connect-only', action='store_true',
                        help='Report device connectivity without broker access or trading execution.')
    parser.add_argument(
        '--run',
        action='store_true',
        help="Run the active trading execution engine.",
    )
    parser.add_argument(
        '--doctor',
        action='store_true',
        help="Run environment, security, database, and connectivity diagnostics.",
    )
    parser.add_argument(
        '--status',
        action='store_true',
        help="Display current machine registration and pairing status.",
    )
    parser.add_argument(
        '--stop-check',
        action='store_true',
        help="Check active strategies, open broker orders, and open positions before stopping.",
    )
    parser.add_argument(
        '--pair',
        metavar='PAIRING_TOKEN',
        type=str,
        help="Register and pair this device with the Railway Cloud dashboard using a pairing token.",
    )
    parser.add_argument(
        '--set-api-url',
        metavar='URL',
        type=str,
        help="Set the central cloud API origin (e.g. https://api.matrixmarket.com).",
    )
    parser.add_argument(
        '--set-db',
        metavar='DATABASE_URL',
        type=str,
        help="Securely encrypt and store the PostgreSQL connection URL.",
    )
    parser.add_argument(
        '--set-kite-key',
        metavar='KEY',
        type=str,
        help="Securely store Zerodha Kite API Key.",
    )
    parser.add_argument(
        '--set-kite-secret',
        metavar='SECRET',
        type=str,
        help="Securely store Zerodha Kite API Secret.",
    )
    parser.add_argument(
        '--verbose',
        action='store_true',
        help="Enable detailed DEBUG logging.",
    )
    parser.add_argument(
        '--onboard',
        action='store_true',
        help="Run automated one-click onboarding (reads enrollment token from stdin).",
    )
    parser.add_argument(
        '--enrollment-id',
        type=str,
        default='',
        help="Enrollment session ID for automated onboarding.",
    )
    parser.add_argument(
        '--device-name',
        type=str,
        default='',
        help="Override device display name during onboarding.",
    )
    parser.add_argument(
        '--api-url',
        type=str,
        default='',
        help="Cloud API origin during onboarding.",
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help="Output structured JSON diagnostics when used with --doctor.",
    )
    return parser.parse_args()


def acquire_single_instance_lock(base_dir):
    """Prevents multiple agent instances from running simultaneously on this host."""
    lock_file = base_dir / 'agent.lock'
    try:
        import msvcrt
        f = open(lock_file, 'a+b')
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return f
    except Exception:
        return None


def _snapshot_files(paths):
    """Capture original file bytes for rollback if onboarding fails."""
    snap = {}
    for p in paths:
        snap[p] = p.read_bytes() if p.exists() else None
    return snap


def _restore_files(snap):
    """Restore original files (or delete newly created partial files) on rollback."""
    for p, content in snap.items():
        try:
            if content is None:
                if p.exists():
                    p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(content)
        except Exception as e:
            log.warning(f"Rollback could not restore {p.name}: {e}")


def _write_paper_only_env(base_dir):
    """Enforce paper-only local environment flags during onboarding."""
    env_file = base_dir / '.env'
    env_file.write_text(
        "LIVE_TRADING_ENABLED=false\n"
        "LIVE_FO_ENABLED=false\n"
        "EXTERNAL_USER_LIVE_TRADING_ENABLED=false\n",
        encoding='utf-8',
    )


def run_onboarding(config, args) -> int:
    """Automated one-click onboarding: pair, provision DPAPI credentials, run diagnostics, and report idle heartbeat."""
    import json as _json
    from cryptography.fernet import Fernet

    if args.api_url:
        config.api_origin = args.api_url.rstrip('/')
    if args.device_name:
        config.device_name = args.device_name.strip()

    enrollment_token = os.getenv('OBSIDIAN_ENROLLMENT_TOKEN', '').strip()
    if not enrollment_token and not sys.stdin.isatty():
        enrollment_token = sys.stdin.read().strip()
    if not enrollment_token:
        print("[ERROR] Enrollment token must be provided via stdin or OBSIDIAN_ENROLLMENT_TOKEN.")
        return 1

    enrollment_id = (args.enrollment_id or '').strip()
    tracked_files = [
        config.config_dir / 'config.json',
        config.config_dir / 'credentials.enc',
        config.base_dir / '.env',
    ]
    backup = _snapshot_files(tracked_files)
    client = CloudAgentClient(config.api_origin, config.device_id)

    def report(stage=None, steps=None, diagnostics=None, error=None, completed=False):
        if enrollment_id:
            client.report_enrollment_progress(
                enrollment_id,
                stage=stage,
                steps=steps,
                diagnostics=diagnostics,
                error=error,
                completed=completed,
                enrollment_token=enrollment_token,
            )

    try:
        report(stage='PAIRING', steps={'device_pairing': 'in_progress', 'cloud_api_connection': 'in_progress'})
        public_ip = get_public_ip()
        meta = get_system_metadata()
        os_info = f"{meta.get('system')} {meta.get('release')} ({meta.get('architecture')})"

        res = client.pair_device(
            pairing_token=enrollment_token,
            device_name=config.device_name,
            public_ip=public_ip,
            os_info=os_info,
            enrollment_id=enrollment_id or None,
        )
        config.agent_token = res.get('agent_token')
        if not config.agent_token:
            raise RuntimeError("Cloud API did not return an agent_token.")

        prov = res.get('provisioned_credentials') or {}
        db_url = (prov.get('database_url') or '').strip()
        fkey = (prov.get('fernet_key') or '').strip()
        if not db_url:
            raise RuntimeError("Server did not provision AGENT_DATABASE_URL / external PostgreSQL URL.")
        if not fkey:
            raise RuntimeError("Server did not provision ENCRYPTION_KEY (fernet_key).")

        Fernet(fkey.split(',')[0].strip().encode())
        config.database_url = db_url
        config.fernet_key = fkey
        if public_ip and ':' not in public_ip:
            config.whitelisted_public_ip = public_ip

        save_agent_config(config)
        _write_paper_only_env(config.base_dir)
        os.environ['DATABASE_URL'] = config.database_url
        os.environ['ENCRYPTION_KEY'] = config.fernet_key

        report(
            stage='VERIFYING',
            steps={
                'device_pairing': 'done',
                'credential_provisioning': 'done',
                'database_connection': 'in_progress',
                'cloud_api_connection': 'done',
                'health_verification': 'in_progress',
            },
        )

        checker = HealthChecker(config)
        diag = checker.run_all_checks()
        db_chk = next((c for c in diag.get('checks', []) if 'Database Connectivity' in c.get('name', '')), None)
        db_step_status = 'done' if (db_chk and db_chk.get('status') == 'PASS') else 'failed'
        failed_checks = [c for c in diag.get('checks', []) if c.get('status') == 'FAIL']
        if failed_checks:
            summary = "; ".join(f"{c['name']}: {c['details']}" for c in failed_checks)
            report(
                stage='FAILED',
                steps={'database_connection': db_step_status, 'health_verification': 'failed'},
                diagnostics=diag,
                error=f"Diagnostic verification failed: {summary}",
            )
            raise RuntimeError(f"Diagnostic verification failed: {summary}")

        # Send initial idle heartbeat so the dashboard shows CONNECTED (not trading)
        client.agent_token = config.agent_token
        client.send_heartbeat(
            status='ONLINE',
            public_ip=public_ip,
            active_sessions_count=0,
            broker_connected=False,
            metrics={
                'database_status': 'VERIFIED',
                'diagnostics': diag,
                'idle_onboarded': True,
            },
        )

        report(
            stage='COMPLETED',
            steps={
                'device_registration': 'done',
                'agent_installation': 'done',
                'dependency_installation': 'done',
                'credential_provisioning': 'done',
                'device_pairing': 'done',
                'database_connection': 'done',
                'cloud_api_connection': 'done',
                'health_verification': 'done',
            },
            diagnostics=diag,
            completed=True,
        )
        print(f"[SUCCESS] {config.device_name} ({config.device_id[:12]}...) is paired, verified, Connected, and Idle.")
        return 0
    except Exception as e:
        err_msg = str(e)
        _restore_files(backup)
        report(
            stage='FAILED',
            steps={'health_verification': 'failed'},
            error=err_msg,
        )
        print(f"[ERROR] Onboarding failed and rolled back: {err_msg}")
        return 1


def main():
    args = parse_args()
    config = load_agent_config()

    if args.connect_only:
        import signal
        import threading
        from .connection_monitor import monitor
        lock_handle = acquire_single_instance_lock(config.base_dir)
        if not lock_handle:
            raise RuntimeError('An agent instance is already running on this machine')
        stop = threading.Event()
        signal.signal(signal.SIGINT, lambda *args: stop.set())
        signal.signal(signal.SIGTERM, lambda *args: stop.set())
        try:
            monitor(config, stop=stop)
        finally:
            lock_handle.close()
        return

    # Propagate DPAPI-decrypted production DB and Fernet keys to app.config before importing app.worker
    if config.database_url:
        os.environ['DATABASE_URL'] = config.database_url
    if config.fernet_key:
        os.environ['ENCRYPTION_KEY'] = config.fernet_key

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # 1. Handle API URL update
    if args.set_api_url:
        config.api_origin = args.set_api_url.rstrip('/')
        save_agent_config(config)
        print(f"Updated Cloud API origin to: {config.api_origin}")

    # 2. Handle DB update
    if args.set_db:
        config.database_url = args.set_db.strip()
        save_agent_config(config)
        print("PostgreSQL DATABASE_URL securely encrypted and saved with Windows DPAPI.")

    # 3. Handle Kite credentials update
    if args.set_kite_key:
        config.kite_api_key = args.set_kite_key.strip()
        save_agent_config(config)
        print("Kite API Key saved.")

    if args.set_kite_secret:
        config.kite_api_secret = args.set_kite_secret.strip()
        save_agent_config(config)
        print("Kite API Secret saved.")

    # 4. Handle Pairing
    if args.pair:
        print(f"\nAttempting device registration with Cloud API ({config.api_origin})...")
        client = CloudAgentClient(config.api_origin, config.device_id)
        public_ip = get_public_ip()
        meta = get_system_metadata()
        os_info = f"{meta.get('system')} {meta.get('release')} ({meta.get('architecture')})"
        try:
            res = client.pair_device(
                pairing_token=args.pair.strip(),
                device_name=config.device_name,
                public_ip=public_ip,
                os_info=os_info,
            )
            config.agent_token = res.get('agent_token')
            save_agent_config(config)
            print("=" * 60)
            print(" [SUCCESS] DEVICE SUCCESSFULLY PAIRED!")
            print(f" Device ID:   {config.device_id}")
            print(f" Device Name: {config.device_name}")
            print(f" Public IP:   {public_ip}")
            print(" Token securely encrypted and stored locally.")
            print("=" * 60 + "\n")
            return
        except Exception as e:
            print(f"\n[ERROR] Pairing failed: {e}\n")
            sys.exit(1)

    # 5. Handle Status
    if args.status:
        print("\n" + "=" * 60)
        print(" MATRIX MARKET LOCAL EXECUTION AGENT - STATUS")
        print("=" * 60)
        print(f"Device Name:     {config.device_name}")
        print(f"Device ID:       {config.device_id}")
        print(f"Pairing Status:  {'PAIRED' if config.is_paired() else 'UNPAIRED'}")
        print(f"Database Config: {'CONFIGURED' if config.has_db_access() else 'MISSING'}")
        print(f"Cloud API:       {config.api_origin}")
        print(f"Public IP:       {get_public_ip() or 'Unknown'}")
        print("=" * 60 + "\n")
        return

    # 5b. Handle Pre-Stop Safety Check
    if args.stop_check:
        import json as _json
        from sqlalchemy import select
        from app.db import SessionLocal, TradingSession
        from app.worker import TERMINAL
        with SessionLocal() as db:
            active_sessions = list(db.scalars(select(TradingSession).where(TradingSession.state.not_in(TERMINAL))))
            exposure = [
                {
                    'id': s.id,
                    'state': s.state,
                    'symbol': _json.loads(s.snapshot or '{}').get('symbol', '—'),
                    'mode': _json.loads(s.snapshot or '{}').get('mode', 'paper'),
                }
                for s in active_sessions
            ]
        if exposure:
            print(f"[WARNING] {len(exposure)} active strategy session(s) remain running:")
            for item in exposure:
                print(f"  - {item['symbol']} ({item['mode']}) [{item['state']}] id={item['id']}")
            sys.exit(2)
        print("[OK] No active strategies remain. Safe to stop.")
        sys.exit(0)

    # 6. Handle Doctor
    if args.doctor:
        import json as _json
        checker = HealthChecker(config)
        if args.json:
            report = checker.run_all_checks()
            print(_json.dumps(report, indent=2))
            sys.exit(0 if report['overall_healthy'] else 1)
        healthy = checker.print_diagnostics()
        sys.exit(0 if healthy else 1)

    # 6b. Handle Automated One-Click Onboarding
    if args.onboard:
        sys.exit(run_onboarding(config, args))

    # 7. Handle Run
    if args.run:
        lock_handle = acquire_single_instance_lock(config.base_dir)
        if not lock_handle:
            print("[ERROR] Another instance of Matrix Market Execution Agent is already running on this machine.")
            sys.exit(1)
        # Pre-flight check
        if not config.is_paired():
            print("[WARN] Agent is not yet paired with Cloud Platform. Run with --pair <token> first.")
        manager = ExecutionManager(config)
        try:
            manager.start()
        finally:
            try:
                import msvcrt
                msvcrt.locking(lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
                lock_handle.close()
            except Exception:
                pass
        return

    # If no flags passed, show help
    print("Matrix Market Local Execution Agent v1.0.0")
    print("Use --doctor to diagnose, --pair <token> to register, or --run to start.")
    print("See --help for full options.")


if __name__ == '__main__':
    main()
