from datetime import datetime
from typing import Literal
from decimal import Decimal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .domain import money


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Credentials(Strict):
    otp: str | None = Field(default=None, max_length=64)
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    password: str = Field(min_length=12, max_length=128)


class Registration(Credentials):
    token: str = Field(min_length=20, max_length=128)


class Invitation(Strict):
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    role: Literal['member', 'readonly', 'administrator'] = 'member'


class EmailRequest(Strict):
    email: str = Field(max_length=254)


class TokenRequest(Strict):
    token: str = Field(min_length=20, max_length=128)


class Reset(TokenRequest):
    password: str = Field(min_length=12, max_length=128)


class KiteAppConfigInput(Strict):
    api_key: str = Field(min_length=4, max_length=64, pattern=r'^[A-Za-z0-9_-]+$')
    api_secret: str = Field(min_length=4, max_length=128)
    expected_user: str = Field(min_length=2, max_length=32, pattern=r'^[A-Za-z0-9_-]+$')


class DirectBrokerOrderInput(Strict):
    exchange: Literal['NSE', 'BSE', 'NFO', 'BFO', 'MCX', 'CDS']
    tradingsymbol: str = Field(min_length=1, max_length=60, pattern=r'^[A-Z0-9&._-]+$')
    transaction_type: Literal['BUY', 'SELL']
    quantity: int = Field(gt=0, le=100000)
    product: Literal['CNC', 'NRML', 'MIS'] = 'NRML'
    order_type: Literal['MARKET', 'LIMIT'] = 'MARKET'
    price: str | None = None
    confirm_live: bool = False


class Rule(Strict):
    version: Literal[1] = 1
    field: Literal['synthetic_price', 'market_price'] = 'synthetic_price'
    operator: Literal['gte', 'lte']
    threshold: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    timeframe: Literal[
        'tick',
        '1m', '2m', '3m', '4m', '5m', '15m', '30m',
        '1h', '2h', '3h', '4h',
        '1d', '1w',
        '1mo', '3mo', '4mo', '6mo', '12mo'
    ] = 'tick'
    max_age_seconds: int = Field(default=10, ge=5, le=300)
    _decimal = field_validator('threshold', mode='before')(money)


class Candle(Strict):
    time: datetime
    open: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    high: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    low: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    close: Decimal = Field(gt=0, max_digits=20, decimal_places=6)
    volume: int = Field(default=0, ge=0, strict=True)
    _decimal = field_validator('open', 'high', 'low', 'close', mode='before')(money)

    @model_validator(mode='after')
    def valid_candle(self):
        if self.time.tzinfo is None:
            raise ValueError('Candle timestamp needs a timezone')
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close) or self.low > self.high:
            raise ValueError('Invalid OHLC ordering')
        return self


class StrategyInput(Strict):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default='', max_length=2000)
    market: Literal['synthetic', 'equity', 'index-futures', 'index-options', 'commodities', 'currency'] = 'synthetic'
    exchange: Literal['SYNTHETIC', 'NSE', 'NFO', 'MCX', 'CDS'] = 'SYNTHETIC'
    mode: Literal['paper', 'live'] = 'paper'
    confirm_live: bool = False
    symbol: str = Field(default='SYNTHETIC-OPTION', min_length=1, max_length=60, pattern=r'^[A-Z0-9&._-]+$')
    tradingsymbol: str | None = Field(default=None, max_length=60, pattern=r'^[A-Z0-9&._-]+$')
    contract_type: Literal['equity', 'future', 'call', 'put'] = 'call'
    product: Literal['MIS', 'NRML', 'CNC'] = 'MIS'
    side: Literal['BUY', 'SELL'] = 'BUY'
    lots: int = Field(default=1, ge=1, le=500)
    lot_size: int = Field(default=1, ge=1, le=100000)
    quantity: int = Field(default=10, gt=0, le=500000)
    timeframe: Literal[
        '1m', '2m', '3m', '4m', '5m', '15m', '30m',
        '1h', '2h', '3h', '4h',
        '1d', '1w',
        '1mo', '3mo', '4mo', '6mo', '12mo'
    ] = '5m'
    condition_type: Literal[
        'PRICE_GTE', 'PRICE_LTE', 'IMMEDIATE', 'CANDLE_BREAKOUT', 'HIGH_BREAKOUT', 'LOW_BREAKOUT',
        'SUPERTREND_BULLISH', 'SUPERTREND_BEARISH',
        'MA_CROSS_9_26', 'MA_CROSS_10_31', 'MA_CROSS_10_50', 'MA_CROSS_20_50', 'MA_CROSS_50_100', 'MA_CROSS_100_200'
    ] = 'PRICE_GTE'
    atr_period: int = Field(default=10, ge=2, le=100)
    st_multiplier: Decimal = Field(default=Decimal('3'), gt=0, le=20, decimal_places=4)
    expiry: str | None = Field(default=None, max_length=20)
    strike: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    option_type: Literal['CE', 'PE'] | None = None
    min_volume: int | None = Field(default=None, ge=1)
    entry_rule: Rule | None = None
    candles: list[Candle] = Field(default_factory=list)
    start_at: datetime
    stop_entry_at: datetime
    exit_at: datetime
    timezone: Literal['Asia/Kolkata'] = 'Asia/Kolkata'
    target: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    max_loss: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    trailing_stop_loss: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    max_position_value: Decimal = Field(default=Decimal('10000'), gt=0, le=100000000, decimal_places=4)
    per_trade_loss: Decimal = Field(default=Decimal('100'), gt=0, max_digits=16, decimal_places=4)
    fees_per_fill: Decimal = Field(default=Decimal('0'), ge=0, max_digits=16, decimal_places=4)
    slippage: Decimal = Field(default=Decimal('0.05'), ge=0, le=50, decimal_places=4)
    fill_quantity: int = Field(default=5, gt=0, le=500000)
    latency_ticks: int = Field(default=1, ge=0, le=30)
    fault: Literal['none', 'reject', 'margin', 'timeout', 'disconnect', 'stale', 'manual_conflict'] = 'none'
    pnl_basis: Literal['estimated_net'] = 'estimated_net'
    max_entries: Literal[1] = 1
    _decimal = field_validator(
        'target', 'max_loss', 'max_position_value', 'per_trade_loss', 'fees_per_fill', 'slippage', 'st_multiplier', 'strike', 'trailing_stop_loss',
        mode='before'
    )(lambda v: None if v is None else money(v))

    @model_validator(mode='after')
    def schedule(self):
        if any(t.tzinfo is None for t in [self.start_at, self.stop_entry_at, self.exit_at]):
            raise ValueError('Schedule requires explicit timezone offsets')
        if not self.start_at < self.stop_entry_at < self.exit_at:
            raise ValueError('Require start < stop-entry < exit')
        if (self.exit_at - self.start_at).total_seconds() > 86400:
            raise ValueError('Session cannot exceed 24 hours')
        if self.market == 'synthetic':
            if self.mode != 'paper':
                raise ValueError('Synthetic instrument supports paper mode only')
            if self.symbol != 'SYNTHETIC-OPTION' or self.side != 'BUY':
                raise ValueError('Synthetic instrument is locked to BUY SYNTHETIC-OPTION')
            if self.slippage % Decimal('0.05'):
                raise ValueError('Slippage must align to synthetic tick size 0.05')
        else:
            if self.mode == 'live' and not self.confirm_live:
                raise ValueError('Live real-money execution requires confirm_live=True')
            if self.condition_type in {'PRICE_GTE', 'PRICE_LTE'} and not self.entry_rule:
                raise ValueError('Price threshold condition requires an explicit threshold value')
        return self


class JournalInput(Strict):
    note: str = Field(min_length=1, max_length=5000)
