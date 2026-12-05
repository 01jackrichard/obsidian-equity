import os
from pydantic import field_validator
from urllib.parse import urlsplit
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    database_url: str = 'sqlite:///./hermes.db'
    agent_database_url: str = ''
    redis_url: str = 'redis://localhost:6379/0'
    public_origin: str = 'http://localhost:3000'
    secure_cookies: bool = True
    live_trading_enabled: bool = False
    execution_journal_ready: bool = False
    live_fo_enabled: bool = False
    external_user_live_trading_enabled: bool = False
    require_mfa: bool = False
    encryption_key: str = ''
    kite_api_key: str = ''
    kite_api_secret: str = ''
    kite_expected_user: str = ''
    kite_owner_user_id: str = ''
    smtp_host: str = ''
    smtp_port: int = 587
    smtp_user: str = ''
    smtp_password: str = ''
    smtp_from: str = ''

    @field_validator('database_url', 'agent_database_url', mode='before')
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Ensure postgres:// and postgresql:// URLs use the installed psycopg v3 driver."""
        if not isinstance(value, str):
            return value
        if value.startswith('postgres://'):
            return 'postgresql+psycopg://' + value[len('postgres://'):]
        if value.startswith('postgresql://'):
            return 'postgresql+psycopg://' + value[len('postgresql://'):]
        return value

    def get_agent_database_url(self) -> str:
        """Return the external TLS PostgreSQL URL for local execution agents, or empty if unavailable."""
        candidate = (self.agent_database_url or '').strip()
        if candidate:
            return candidate
        db = (self.database_url or '').strip()
        if db.startswith('postgresql') and '.railway.internal' not in db:
            return db
        return ''

    @field_validator('public_origin', mode='before')
    @classmethod
    def normalize_public_origin(cls, value: str) -> str:
        """Strip trailing slashes so Origin header comparisons match browser values."""
        if not isinstance(value, str):
            return value
        value=value.rstrip('/')
        parsed=urlsplit(value)
        if parsed.scheme not in {'http','https'} or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
            raise ValueError('PUBLIC_ORIGIN must be an HTTP(S) origin without credentials, path, query or fragment')
        return value

    def assert_safe(self):
        from cryptography.fernet import Fernet
        origin=urlsplit(self.public_origin)
        if origin.hostname not in {'localhost','127.0.0.1','::1'} and (origin.scheme!='https' or not self.secure_cookies):
            raise RuntimeError('Remote deployments require HTTPS PUBLIC_ORIGIN and SECURE_COOKIES=true')
        if self.encryption_key:
            try:
                keys = [k.strip() for k in self.encryption_key.split(',') if k.strip()]
                if not keys:
                    raise ValueError('Empty key')
                for k in keys:
                    Fernet(k)
            except (ValueError, TypeError):
                raise RuntimeError('ENCRYPTION_KEY must be a valid Fernet key') from None
        if (self.live_trading_enabled or self.live_fo_enabled or self.external_user_live_trading_enabled) and not self.encryption_key:
            raise RuntimeError('Encryption key is required when live execution is enabled')

settings = Settings(_env_file=os.getenv('HERMES_ENV_FILE','.env'))
settings.assert_safe()
