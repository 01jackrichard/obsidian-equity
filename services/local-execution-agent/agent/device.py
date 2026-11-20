"""Hardware device identification and public IPv4 resolution."""
import os
import platform
import re
import socket
import sys
import uuid
import logging
from pathlib import Path
from typing import Dict, Any, Optional

log = logging.getLogger('execution_agent.device')

IPV4_REGEX = re.compile(r'^(?:[0-9]{1,3}\.){3}[0-9]{1,3}$')


def get_persistent_device_id(config_dir: Path) -> str:
    """Retrieves or generates a persistent, unique device identifier for this computer."""
    id_file = config_dir / 'device_id.txt'
    if id_file.exists():
        stored_id = id_file.read_text(encoding='utf-8').strip()
        if stored_id:
            return stored_id

    # Try reading Windows MachineGuid
    hardware_id = None
    if sys.platform.startswith('win'):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Cryptography') as key:
                hardware_id, _ = winreg.QueryValueEx(key, 'MachineGuid')
        except Exception:
            pass

    device_id = hardware_id or str(uuid.uuid4())
    try:
        config_dir.mkdir(parents=True, exist_ok=True)
        id_file.write_text(device_id, encoding='utf-8')
    except Exception as e:
        log.warning(f"Could not persist device_id to {id_file}: {e}")

    return device_id


def get_device_info(config_dir: Path, custom_name: Optional[str] = None) -> Dict[str, Any]:
    """Collects machine identity and platform specifications."""
    dev_id = get_persistent_device_id(config_dir)
    hostname = custom_name or os.environ.get('COMPUTERNAME') or platform.node() or 'Windows-Trader'

    return {
        'device_id': dev_id,
        'device_name': hostname,
        'hostname': platform.node(),
        'os': platform.system(),
        'os_release': platform.release(),
        'os_version': platform.version(),
        'architecture': platform.machine(),
        'python_version': platform.python_version(),
    }


def get_hardware_device_id(config_dir: Optional[Path] = None) -> str:
    """Convenience alias for get_persistent_device_id."""
    if config_dir is None:
        config_dir = Path(__file__).resolve().parent.parent / 'config'
    return get_persistent_device_id(config_dir)


def get_system_metadata(config_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Convenience alias for get_device_info."""
    if config_dir is None:
        config_dir = Path(__file__).resolve().parent.parent / 'config'
    info = get_device_info(config_dir)
    return {
        'device_id': info['device_id'],
        'device_name': info['device_name'],
        'hostname': info['hostname'],
        'system': info['os'],
        'release': info['os_release'],
        'architecture': info['architecture'],
        'python_version': info['python_version'],
    }


def fetch_public_ipv4() -> Optional[str]:
    """Resolves outbound public IPv4 address using reliable lookup services."""
    import httpx

    providers = [
        'https://api.ipify.org',
        'https://icanhazip.com',
        'https://ifconfig.me/ip',
    ]

    for url in providers:
        try:
            with httpx.Client(timeout=4.0) as client:
                resp = client.get(url)
                if resp.status_code == 200:
                    ip = resp.text.strip()
                    if IPV4_REGEX.match(ip):
                        return ip
        except Exception:
            continue

    log.warning("Could not automatically resolve public IPv4 address")
    return None


def get_public_ip() -> Optional[str]:
    """Convenience alias for fetch_public_ipv4."""
    return fetch_public_ipv4()


