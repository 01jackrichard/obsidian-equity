"""Pure deterministic domain. No network, clock, database or binary money floats."""
from dataclasses import dataclass, field
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from enum import StrEnum


def money(value) -> Decimal:
    if isinstance(value, (float, bool)):
        raise ValueError('Financial values must be decimal strings')
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError):
        raise ValueError('Invalid decimal')
    if not result.is_finite():
        raise ValueError('Decimal must be finite')
    return result


class State(StrEnum):
    DRAFT = 'DRAFT'
    VALIDATING = 'VALIDATING'
    READY = 'READY'
    SCHEDULED = 'SCHEDULED'
    STARTING = 'STARTING'
    ACTIVE = 'ACTIVE'
    ENTRY_PAUSED = 'ENTRY_PAUSED'
    EXITING = 'EXITING'
    RECONCILING = 'RECONCILING'
    COMPLETED = 'COMPLETED'
    STOPPED = 'STOPPED'
    FAILED = 'FAILED'
    MANUAL_INTERVENTION_REQUIRED = 'MANUAL_INTERVENTION_REQUIRED'


TRANSITIONS = {
    State.DRAFT: {State.VALIDATING, State.STOPPED},
    State.VALIDATING: {State.READY, State.FAILED},
    State.READY: {State.SCHEDULED, State.STARTING, State.STOPPED},
    State.SCHEDULED: {State.STARTING, State.STOPPED},
    State.STARTING: {State.ACTIVE, State.RECONCILING, State.FAILED},
    State.ACTIVE: {State.ENTRY_PAUSED, State.EXITING, State.RECONCILING},
    State.ENTRY_PAUSED: {State.ACTIVE, State.EXITING, State.RECONCILING},
    State.EXITING: {State.RECONCILING, State.MANUAL_INTERVENTION_REQUIRED},
    State.RECONCILING: {State.EXITING, State.COMPLETED, State.MANUAL_INTERVENTION_REQUIRED},
}


def transition(current: str, target: str) -> str:
    if State(target) not in TRANSITIONS.get(State(current), set()):
        raise ValueError(f'Illegal transition: {current} → {target}')
    return target


@dataclass(frozen=True)
class Instrument:
    symbol: str
    lot_size: int
    tick_size: Decimal
    expiry: date
    updated: datetime
    kind: str = 'CE'
    segment: str = 'SYNTHETIC'
    freeze_quantity: int = 10000
    active: bool = True

    def validate(self, quantity: int, price: Decimal, now: datetime):
        if not self.active or self.expiry < now.date():
            raise ValueError('Inactive or expired contract')
        if not 0 <= (now - self.updated).total_seconds() <= 86400:
            raise ValueError('Stale instrument master')
        if self.lot_size <= 0 or quantity <= 0 or quantity % self.lot_size:
            raise ValueError('Quantity must be a positive multiple of lot size')
        if quantity > self.freeze_quantity:
            raise ValueError('Freeze quantity exceeded')
        if self.tick_size <= 0 or price <= 0 or price % self.tick_size:
            raise ValueError('Price is not aligned to tick size')


@dataclass
class Order:
    id: str
    quantity: int
    side: str
    state: str = 'CREATED'
    filled: int = 0
    average: Decimal = Decimal('0')
    executions: set[str] = field(default_factory=set)

    def fill(self, execution_id: str, quantity: int, price: Decimal):
        if execution_id in self.executions:
            return
        if quantity <= 0 or self.filled + quantity > self.quantity or price <= 0:
            raise ValueError('Invalid fill')
        if self.state in {'REJECTED', 'COMPLETE'}:
            raise ValueError('Fill on terminal order')
        self.average = (self.average * self.filled + price * quantity) / (self.filled + quantity)
        self.filled += quantity
        self.executions.add(execution_id)
        self.state = 'COMPLETE' if self.filled == self.quantity else 'PARTIALLY_FILLED'

    def cancel(self):
        if self.state in {'AMBIGUOUS', 'SUBMITTING', 'RECONCILIATION_REQUIRED'}:
            raise ValueError('Reconciliation required before cancellation')
        if self.state != 'COMPLETE':
            self.state = 'CANCELLED'


def pnl(side: str, quantity: int, entry: Decimal, mark: Decimal, fees: Decimal = Decimal('0')):
    if side not in {'BUY', 'SELL'} or quantity < 0 or fees < 0:
        raise ValueError('Invalid position')
    gross = (mark - entry) * quantity * (1 if side == 'BUY' else -1)
    return {'gross': gross, 'estimated_fees': fees, 'estimated_net': gross - fees}


def protective_action(value: Decimal, target: Decimal, loss: Decimal, now: datetime,
                      exit_at: datetime, tick_at: datetime, emergency=False):
    if emergency:
        return 'EMERGENCY_STOP'
    if now >= exit_at:
        return 'TIME_EXIT'
    if not 0 <= (now - tick_at).total_seconds() <= 10:
        return 'STALE_DATA'
    if value <= -loss:
        return 'MAXIMUM_LOSS'
    if value >= target:
        return 'PROFIT_TARGET'
    return None


def risk_check(kind: str, side: str, quantity: int, price: Decimal, max_quantity: int,
               max_value: Decimal, available: Decimal):
    if kind not in {'CE', 'PE'} or side != 'BUY':
        raise ValueError('This release permits long-option paper simulation only')
    if quantity <= 0 or quantity > max_quantity or price * quantity > max_value:
        raise ValueError('Exposure limit exceeded')
    if price * quantity > available:
        raise ValueError('Insufficient simulated funds')


def reconcile(expected: int, observed: int, ambiguous: bool, manual_conflict: bool):
    if ambiguous or manual_conflict or expected != observed:
        return 'MANUAL_INTERVENTION_REQUIRED'
    return 'COMPLETED' if observed == 0 else 'EXITING'


def account_daily_pnl(sessions_data: list[dict]) -> dict:
    realized = Decimal('0')
    unrealized = Decimal('0')
    fees = Decimal('0')
    for d in sessions_data:
        realized += money(d.get('realized', '0'))
        unrealized += money(d.get('unrealized', '0'))
        fees += money(d.get('fees', '0'))
    net = realized + unrealized - fees
    return {
        'realized': realized,
        'unrealized': unrealized,
        'fees': fees,
        'net': net
    }


def evaluate_fundamental_filters(
    volume_enabled: bool,
    minimum_volume: int,
    ma_enabled: bool,
    ma_period: int,
    candles: list,
    current_price: Decimal | None = None
) -> tuple[bool, str | None]:
    if not volume_enabled and not ma_enabled:
        return True, None
    if not candles:
        return False, 'MISSING_CANDLE_DATA'

    last_candle = candles[-1]
    last_volume = last_candle['volume'] if isinstance(last_candle, dict) else getattr(last_candle, 'volume')

    if volume_enabled and last_volume < minimum_volume:
        return False, f'VOLUME_BELOW_THRESHOLD:{last_volume}<{minimum_volume}'

    if ma_enabled:
        if len(candles) < ma_period:
            return False, f'INSUFFICIENT_CANDLES_FOR_MA:{len(candles)}<{ma_period}'
        closes = [
            Decimal(str(c['close'] if isinstance(c, dict) else getattr(c, 'close')))
            for c in candles[-ma_period:]
        ]
        sma = sum(closes, Decimal('0')) / Decimal(ma_period)
        price = current_price
        if price is None:
            last_c = candles[-1]
            price = Decimal(str(last_c['close'] if isinstance(last_c, dict) else getattr(last_c, 'close')))
        if price <= sma:
            return False, f'PRICE_BELOW_OR_EQUAL_MA:{price}<={sma}'

    return True, None


def check_daily_lockout(daily_net: Decimal, daily_target: Decimal, daily_loss: Decimal) -> str | None:
    if daily_net >= daily_target:
        return 'DAILY_TARGET_REACHED'
    if daily_net <= -daily_loss:
        return 'DAILY_LOSS_LIMIT_REACHED'
    return None


def check_session_hours(clock_ist_time: str, open_time: str, close_time: str) -> str | None:
    if clock_ist_time < open_time:
        return 'PRE_OPEN'
    if clock_ist_time >= close_time:
        return 'SQUARE_OFF'
    return None

