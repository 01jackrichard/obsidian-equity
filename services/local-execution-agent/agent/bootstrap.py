"""Agent bootstrap, directory resolution, and unified configuration management."""
import os
import sys
import json
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, Any, Optional

from .security import load_secure_credentials, save_secure_credentials
from .device import get_hardware_device_id, get_system_metadata, get_public_ip
from .logging_config import setup_logging

log = logging.getLogger('execution_agent.bootstrap')


@dataclass
class AgentConfig:
    base_dir: Path
    config_dir: Path
    logs_dir: Path
    
    device_id: str
    device_name: str
    api_origin: str
    
    agent_token: Optional[str] = None
    database_url: Optional[str] = None
    fernet_key: Optional[str] = None
    kite_api_key: Optional[str] = None
    kite_api_secret: Optional[str] = None
    
    poll_interval_seconds: float = 1.0
    heartbeat_interval_seconds: float = 10.0
    use_websocket: bool = True
    use_gtt_safety: bool = True
    whitelisted_public_ip: Optional[str] = None
    
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def is_paired(self) -> bool:
        return bool(self.agent_token)
    
    def has_db_access(self) -> bool:
        return bool(self.database_url)


def get_agent_root() -> Path:
    """Returns the root directory of the local execution agent service."""
    # current file is .../services/local-execution-agent/agent/bootstrap.py
    return Path(__file__).resolve().parent.parent


def init_agent_directories(root_dir: Optional[Path] = None) -> tuple[Path, Path, Path]:
    """Ensures config, logs, and agent directories exist and returns their paths."""
    base = root_dir or get_agent_root()
    config_dir = base / 'config'
    logs_dir = base / 'logs'
    config_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    return base, config_dir, logs_dir


def ensure_core_api_in_syspath(base_dir: Optional[Path] = None) -> Optional[Path]:
    """Dynamically resolves and injects services/api into sys.path without hardcoded directories."""
    base = base_dir or get_agent_root()
    # Candidate 1: relative to repo: .../services/local-execution-agent -> .../services/api
    cand1 = base.parent / 'api'
    if (cand1 / 'app' / 'worker.py').exists():
        if str(cand1) not in sys.path:
            sys.path.insert(0, str(cand1))
        return cand1

    # Candidate 2: CORE_API_PATH environment variable
    env_path = os.getenv('CORE_API_PATH')
    if env_path:
        cand2 = Path(env_path)
        if (cand2 / 'app' / 'worker.py').exists():
            if str(cand2) not in sys.path:
                sys.path.insert(0, str(cand2))
            return cand2

    return None


def load_agent_config(root_dir: Optional[Path] = None) -> AgentConfig:
    """Loads configuration by combining config.json, encrypted credentials, and environment overrides."""
    base_dir, config_dir, logs_dir = init_agent_directories(root_dir)
    ensure_core_api_in_syspath(base_dir)
    
    # 1. Initialize logging
    setup_logging(logs_dir)
    
    # 2. Hardware device identity
    device_id = get_hardware_device_id()
    sys_meta = get_system_metadata()
    default_name = f"Node-{sys_meta.get('hostname', 'Local')}"
    
    # 3. Read config.json
    config_path = config_dir / 'config.json'
    raw_config: Dict[str, Any] = {}
    if config_path.exists():
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                raw_config = json.load(f)
        except Exception as e:
            log.warning(f"Could not read config.json: {e}")
            
    # 4. Read credentials.enc
    creds = load_secure_credentials(config_dir)
    
    # 5. Extract settings with environment variable precedence
    api_origin = os.getenv('CLOUD_API_URL') or raw_config.get('api_origin') or 'http://127.0.0.1:8000'
    device_name = raw_config.get('device_name') or default_name
    agent_token = os.getenv('AGENT_TOKEN') or creds.get('agent_token') or raw_config.get('agent_token')
    
    database_url = (
        os.getenv('DATABASE_URL')
        or creds.get('database_url')
        or raw_config.get('database_url')
    )
    fernet_key = (
        os.getenv('ENCRYPTION_KEY')
        or os.getenv('FERNET_KEY')
        or creds.get('fernet_key')
        or raw_config.get('fernet_key')
    )
    kite_api_key = (
        os.getenv('KITE_API_KEY')
        or creds.get('kite_api_key')
        or raw_config.get('kite_api_key')
    )
    kite_api_secret = (
        os.getenv('KITE_API_SECRET')
        or creds.get('kite_api_secret')
        or raw_config.get('kite_api_secret')
    )
    
    poll_interval = float(raw_config.get('poll_interval_seconds', 1.0))
    heartbeat_interval = float(raw_config.get('heartbeat_interval_seconds', 10.0))
    use_websocket = bool(raw_config.get('use_websocket', True))
    use_gtt_safety = bool(raw_config.get('use_gtt_safety', True))
    whitelisted_public_ip = (
        os.getenv('WHITELISTED_PUBLIC_IP')
        or raw_config.get('whitelisted_public_ip')
    )
    
    config = AgentConfig(
        base_dir=base_dir,
        config_dir=config_dir,
        logs_dir=logs_dir,
        device_id=device_id,
        device_name=device_name,
        api_origin=api_origin,
        agent_token=agent_token,
        database_url=database_url,
        fernet_key=fernet_key,
        kite_api_key=kite_api_key,
        kite_api_secret=kite_api_secret,
        poll_interval_seconds=poll_interval,
        heartbeat_interval_seconds=heartbeat_interval,
        use_websocket=use_websocket,
        use_gtt_safety=use_gtt_safety,
        whitelisted_public_ip=whitelisted_public_ip,
        metadata=sys_meta,
    )
    
    return config


def save_agent_config(config: AgentConfig) -> None:
    """Persists public settings to config.json and sensitive credentials to credentials.enc."""
    public_dict = {
        'device_id': config.device_id,
        'device_name': config.device_name,
        'api_origin': config.api_origin,
        'poll_interval_seconds': config.poll_interval_seconds,
        'heartbeat_interval_seconds': config.heartbeat_interval_seconds,
        'use_websocket': config.use_websocket,
        'use_gtt_safety': config.use_gtt_safety,
    }
    if config.whitelisted_public_ip:
        public_dict['whitelisted_public_ip'] = config.whitelisted_public_ip
    
    config_path = config.config_dir / 'config.json'
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(public_dict, f, indent=2)
        
    creds_dict = {}
    if config.agent_token:
        creds_dict['agent_token'] = config.agent_token
    if config.database_url:
        creds_dict['database_url'] = config.database_url
    if config.fernet_key:
        creds_dict['fernet_key'] = config.fernet_key
    if config.kite_api_key:
        creds_dict['kite_api_key'] = config.kite_api_key
    if config.kite_api_secret:
        creds_dict['kite_api_secret'] = config.kite_api_secret
        
    save_secure_credentials(config.config_dir, creds_dict)
    log.info("Agent configuration and secure credentials successfully saved")
