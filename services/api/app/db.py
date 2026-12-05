from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import create_engine, String, Integer, Text, Boolean, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from .config import settings

def uid(): return str(uuid4())
def now(): return datetime.now(timezone.utc).isoformat()
class Base(DeclarativeBase): pass
class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(24), default='member')
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[str] = mapped_column(String(40), default='')
class LoginSession(Base):
    __tablename__ = 'login_sessions'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    csrf: Mapped[str] = mapped_column(String(64))
    expires: Mapped[str] = mapped_column(String(40))
class Token(Base):
    __tablename__ = 'tokens'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    kind: Mapped[str] = mapped_column(String(24))
    role: Mapped[str] = mapped_column(String(24), default='member')
    expires: Mapped[str] = mapped_column(String(40))
class Strategy(Base):
    __tablename__ = 'strategies'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[int] = mapped_column(Integer, default=1)
    config: Mapped[str] = mapped_column(Text)
    created: Mapped[str] = mapped_column(String(40), default=now)
class TradingSession(Base):
    __tablename__ = 'trading_sessions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    strategy_id: Mapped[str] = mapped_column(String(36))
    state: Mapped[str] = mapped_column(String(40), default='DRAFT')
    snapshot: Mapped[str] = mapped_column(Text)
    data: Mapped[str] = mapped_column(Text, default='{}')
    created: Mapped[str] = mapped_column(String(40), default=now)
class Command(Base):
    __tablename__ = 'commands'
    __table_args__ = (UniqueConstraint('user_id','key'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    session_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(24))
    key: Mapped[str] = mapped_column(String(128))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
class Record(Base):
    __tablename__ = 'records'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    session_id: Mapped[str] = mapped_column(String(36), default='')
    kind: Mapped[str] = mapped_column(String(24), index=True)
    payload: Mapped[str] = mapped_column(Text)
    created: Mapped[str] = mapped_column(String(40), default=now)
class BrokerConnection(Base):
    __tablename__ = 'broker_connections'
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account: Mapped[str] = mapped_column(String(40), unique=True)
    encrypted_token: Mapped[str] = mapped_column(Text)
    expires: Mapped[str] = mapped_column(String(40))
class MfaFactor(Base):
    __tablename__ = 'mfa_factors'
    user_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    encrypted_secret: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_counter: Mapped[int] = mapped_column(Integer, default=-1)
    recovery_hashes: Mapped[str] = mapped_column(Text, default='[]')
    enrollment_expires: Mapped[str] = mapped_column(String(40))

class Heartbeat(Base):
    __tablename__ = 'heartbeats'
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    updated: Mapped[str] = mapped_column(String(40), default=now)


class OrderIntent(Base):
    __tablename__ = 'order_intents'
    __table_args__ = (UniqueConstraint('account', 'signal_id', name='uq_order_intent_signal'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    account: Mapped[str] = mapped_column(String(40), index=True)
    user_id: Mapped[str] = mapped_column(String(36), index=True)
    session_id: Mapped[str] = mapped_column(String(36), index=True)
    signal_id: Mapped[str] = mapped_column(String(128))
    tag: Mapped[str] = mapped_column(String(20), unique=True)
    request: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(40))
    broker_order_id: Mapped[str] = mapped_column(String(64), default='')
    filled_quantity: Mapped[int] = mapped_column(Integer, default=0)
    average_price: Mapped[str] = mapped_column(String(64), default='0')
    broker_status: Mapped[str] = mapped_column(String(40), default='')
    stream_updated: Mapped[str] = mapped_column(String(40), default='')
    error: Mapped[str] = mapped_column(Text, default='')
    created: Mapped[str] = mapped_column(String(40), default=now)
    updated: Mapped[str] = mapped_column(String(40), default=now)


class OrderIntentEvent(Base):
    __tablename__ = 'order_intent_events'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    intent_id: Mapped[str] = mapped_column(String(36), index=True)
    state: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default='{}')
    created: Mapped[str] = mapped_column(String(40), default=now)

is_sqlite = settings.database_url.startswith('sqlite')
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    connect_args={'check_same_thread': False} if is_sqlite else {},
    **({} if is_sqlite else {
        'pool_size': 20,
        'max_overflow': 30,
        'pool_timeout': 30,
        'pool_recycle': 1800,
    })
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)
def get_db():
    with SessionLocal() as db:
        yield db
