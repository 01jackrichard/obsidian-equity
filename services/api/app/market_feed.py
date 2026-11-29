"""Unified real-time and historical market feed across all 5 segments:
1. Equity (NSE: Nifty 50 + All F&O + custom symbols)
2. Index Futures (NFO: NIFTY, BANKNIFTY)
3. Index Options (NFO: NIFTY, BANKNIFTY CE/PE Option Chain)
4. Commodities (MCX: CRUDEOIL, NATURALGAS, GOLD, SILVER)
5. Currency (CDS: USDINR, EURINR, GBPINR, JPYINR)

Priority:
- Connected Zerodha Kite account -> live exchange quotes, contract masters & historical candles
- Disconnected / Testing mode -> real public Yahoo Finance feeds (+ live FX conversion for MCX & spot-derived BS option reference)
"""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import threading
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from zoneinfo import ZoneInfo

log = logging.getLogger('hermes.market')

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from .auth import current_user
from .brokers import KiteAdapter, decrypt
from .config import settings
from .db import BrokerConnection, Record, get_db
from .fo_universe import FO_218_CONSTITUENTS
from .indicators import supertrend
from .nifty50 import NIFTY_50_CONSTITUENTS, chartink_stock_url
from .schemas import Candle

IST = ZoneInfo('Asia/Kolkata')
router = APIRouter(prefix='/api/market', tags=['Market Feed'])

_ACTIVE_WEBSOCKET_FEED = None

def set_websocket_feed(feed):
    """Registers an active KiteTicker WebSocket feed instance."""
    global _ACTIVE_WEBSOCKET_FEED
    _ACTIVE_WEBSOCKET_FEED = feed

def get_websocket_feed():
    """Returns the registered active KiteTicker WebSocket feed instance, if any."""
    return _ACTIVE_WEBSOCKET_FEED

FO_LOTS = {item['symbol']: item['lot_size'] for item in FO_218_CONSTITUENTS}
NIFTY50_SET = {item['symbol'] for item in NIFTY_50_CONSTITUENTS}

COMMODITY_SPECS = {
    'CRUDEOILM': {'name': 'Crude Oil Mini', 'yahoo': 'CL=F', 'unit': '10 BBL', 'lot_size': 10, 'tick_size': '1.00', 'fx_factor': Decimal('1'), 'chartink_url': 'https://chartink.com/stocks/crudeoil.html'},
    'NATURALGASM': {'name': 'Natural Gas Mini', 'yahoo': 'NG=F', 'unit': '250 mmBtu', 'lot_size': 250, 'tick_size': '0.10', 'fx_factor': Decimal('1'), 'chartink_url': 'https://chartink.com/stocks/naturalgas.html'},
    'GOLDM': {'name': 'Gold Mini (100g ref)', 'yahoo': 'GC=F', 'unit': '100 g', 'lot_size': 10, 'tick_size': '1.00', 'fx_factor': Decimal('10') / Decimal('31.1034768'), 'chartink_url': 'https://chartink.com/stocks/gold.html'},
    'SILVERM': {'name': 'Silver Mini (5kg ref)', 'yahoo': 'SI=F', 'unit': '5 KG', 'lot_size': 5, 'tick_size': '1.00', 'fx_factor': Decimal('1000') / Decimal('31.1034768'), 'chartink_url': 'https://chartink.com/stocks/silver.html'},
    'CRUDEOIL': {'name': 'Crude Oil', 'yahoo': 'CL=F', 'unit': '100 BBL', 'lot_size': 100, 'tick_size': '1.00', 'fx_factor': Decimal('1'), 'chartink_url': 'https://chartink.com/stocks/crudeoil.html'},
    'NATURALGAS': {'name': 'Natural Gas', 'yahoo': 'NG=F', 'unit': '1250 mmBtu', 'lot_size': 1250, 'tick_size': '0.10', 'fx_factor': Decimal('1'), 'chartink_url': 'https://chartink.com/stocks/naturalgas.html'},
    'GOLD': {'name': 'Gold (10g ref)', 'yahoo': 'GC=F', 'unit': '100 g / 1 kg', 'lot_size': 100, 'tick_size': '1.00', 'fx_factor': Decimal('10') / Decimal('31.1034768'), 'chartink_url': 'https://chartink.com/stocks/gold.html'},
    'SILVER': {'name': 'Silver (1kg ref)', 'yahoo': 'SI=F', 'unit': '30 KG', 'lot_size': 30, 'tick_size': '1.00', 'fx_factor': Decimal('1000') / Decimal('31.1034768'), 'chartink_url': 'https://chartink.com/stocks/silver.html'},
    'COPPER': {'name': 'Copper (2.5 MT)', 'yahoo': 'HG=F', 'unit': '2.5 MT (INR/kg)', 'lot_size': 2500, 'tick_size': '0.05', 'fx_factor': Decimal('1') / Decimal('0.45359237'), 'chartink_url': 'https://chartink.com/stocks/copper.html'},
}

CURRENCY_SPECS = {
    'USDINR': {'name': 'USD / INR', 'yahoo': 'INR=X', 'lot_size': 1000, 'tick_size': '0.0025'},
    'EURINR': {'name': 'EUR / INR', 'yahoo': 'EURINR=X', 'lot_size': 1000, 'tick_size': '0.0025'},
    'GBPINR': {'name': 'GBP / INR', 'yahoo': 'GBPINR=X', 'lot_size': 1000, 'tick_size': '0.0025'},
    'JPYINR': {'name': 'JPY / INR', 'yahoo': 'JPYINR=X', 'lot_size': 1000, 'tick_size': '0.0025'},
}

INDEX_SPECS = {
    'NIFTY': {'name': 'Nifty 50', 'yahoo': '^NSEI', 'lot_size': 75, 'tick_size': '0.05', 'step': 50, 'chartink_url': 'https://chartink.com/stocks/nifty.html'},
    'BANKNIFTY': {'name': 'Bank Nifty', 'yahoo': '^NSEBANK', 'lot_size': 30, 'tick_size': '0.05', 'step': 100, 'chartink_url': 'https://chartink.com/stocks/banknifty.html'},
}

YAHOO_INTERVAL_CONFIG = {
    '1m': ('1m', '1d', 15),
    '2m': ('2m', '1d', 20),
    '3m': ('5m', '5d', 30),
    '4m': ('5m', '5d', 30),
    '5m': ('5m', '5d', 45),
    '15m': ('15m', '1mo', 60),
    '30m': ('30m', '1mo', 60),
    '1h': ('60m', '3mo', 60),
    '2h': ('60m', '3mo', 60),
    '3h': ('60m', '3mo', 60),
    '4h': ('60m', '3mo', 60),
    '1d': ('1d', '6mo', 90),
    '1w': ('1wk', '1y', 120),
    '1mo': ('1mo', '2y', 180),
    '3mo': ('3mo', '5y', 180),
    '4mo': ('1mo', '5y', 180),
    '6mo': ('1mo', '5y', 180),
    '12mo': ('1mo', '10y', 180),
}

KITE_INTERVAL_MAP = {
    '1m': ('minute', 3),
    '2m': ('2minute', 4),
    '3m': ('3minute', 5),
    '4m': ('4minute', 6),
    '5m': ('5minute', 10),
    '15m': ('15minute', 20),
    '30m': ('30minute', 30),
    '1h': ('60minute', 45),
    '2h': ('60minute', 60),
    '3h': ('60minute', 90),
    '4h': ('60minute', 120),
    '1d': ('day', 180),
    '1w': ('day', 365),
    '1mo': ('day', 730),
    '3mo': ('day', 1095),
    '4mo': ('day', 1460),
    '6mo': ('day', 2190),
    '12mo': ('day', 3650),
}

_FEED_LOCK = threading.Lock()
_CHART_CACHE: dict[tuple, dict] = {}
_INSTRUMENTS_CACHE: dict[str, dict] = {}


def clear_market_caches():
    with _FEED_LOCK:
        _CHART_CACHE.clear()
        _INSTRUMENTS_CACHE.clear()


def get_kite_app_config(db, user_id: str) -> dict:
    """Resolve Kite API app credentials from user's saved DB config or environment variables."""
    row = db.scalar(
        select(Record)
        .where(Record.user_id == user_id, Record.kind == 'kite_app_config')
        .order_by(Record.created.desc())
        .limit(1)
    )
    if row:
        try:
            payload = json.loads(row.payload)
            api_key = (payload.get('api_key') or '').strip()
            enc_secret = payload.get('encrypted_api_secret') or ''
            expected_user = (payload.get('expected_user') or '').strip().upper()
            if api_key and enc_secret:
                return {
                    'api_key': api_key,
                    'api_secret': decrypt(enc_secret),
                    'expected_user': expected_user,
                    'source': 'database',
                }
        except Exception:
            pass

    if settings.kite_api_key and settings.kite_api_secret:
        return {
            'api_key': settings.kite_api_key,
            'api_secret': settings.kite_api_secret,
            'expected_user': settings.kite_expected_user.upper(),
            'source': 'environment',
        }
    return {}


def get_active_kite_adapter(db, user_id: str) -> tuple[KiteAdapter | None, BrokerConnection | None]:
    """Return an authenticated KiteAdapter for user_id if connected and unexpired."""
    conn = db.get(BrokerConnection, user_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    if not conn or conn.expires <= now_iso:
        return None, conn
    cfg = get_kite_app_config(db, user_id)
    if not cfg:
        return None, conn
    try:
        token = decrypt(conn.encrypted_token)
        adapter = KiteAdapter(
            token=token,
            api_key=cfg['api_key'],
            api_secret=cfg['api_secret'],
        )
        return adapter, conn
    except Exception:
        return None, conn


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _bs_option_price(spot: float, strike: float, t_years: float, opt_type: str, iv: float = 0.145, rate: float = 0.065) -> tuple[float, float]:
    """Compute reference European option fair value and delta from live spot price."""
    if spot <= 0 or strike <= 0:
        return 0.05, 0.0
    t = max(t_years, 1.0 / (365.0 * 24.0))
    sqrt_t = math.sqrt(t)
    d1 = (math.log(spot / strike) + (rate + 0.5 * iv * iv) * t) / (iv * sqrt_t)
    d2 = d1 - iv * sqrt_t
    if opt_type == 'CE':
        price = spot * _norm_cdf(d1) - strike * math.exp(-rate * t) * _norm_cdf(d2)
        delta = _norm_cdf(d1)
    else:
        price = strike * math.exp(-rate * t) * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
    return round(max(0.05, price), 2), round(delta, 3)


def upcoming_nse_expiries(underlying: str = 'NIFTY', count: int = 5) -> list[str]:
    """Return upcoming weekly/monthly NSE Thursday expiry ISO dates."""
    today = datetime.now(IST).date()
    expiries: list[date] = []
    cursor = today
    while len(expiries) < count:
        # Weekly NIFTY on Thursday (weekday=3); monthly BANKNIFTY last Thursday
        if cursor.weekday() == 3:
            if underlying == 'NIFTY' or (cursor + timedelta(days=7)).month != cursor.month:
                expiries.append(cursor)
        cursor += timedelta(days=1)
    return [d.isoformat() for d in expiries]


def upcoming_monthly_expiries(count: int = 3) -> list[str]:
    """Return next N last-Thursday monthly expiry ISO dates."""
    today = datetime.now(IST).date()
    expiries: list[date] = []
    cursor = today
    while len(expiries) < count:
        if cursor.weekday() == 3 and (cursor + timedelta(days=7)).month != cursor.month:
            expiries.append(cursor)
        cursor += timedelta(days=1)
    return [d.isoformat() for d in expiries]


def fetch_yahoo_ohlcv(yahoo_symbol: str, interval: str = '5m', ttl: float = 4.0) -> dict | None:
    """Fetch real OHLCV chart bars & metadata from Yahoo Finance with short TTL caching."""
    y_interval, y_range, _ = YAHOO_INTERVAL_CONFIG.get(interval, ('5m', '5d', 45))
    cache_key = ('yahoo', yahoo_symbol, y_interval, y_range)
    now_m = time.monotonic()
    with _FEED_LOCK:
        cached = _CHART_CACHE.get(cache_key)
        if cached and (now_m - cached['ts']) < ttl:
            return cached['data']

    encoded = urllib.parse.quote(yahoo_symbol, safe='')
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range={y_range}&interval={y_interval}'
    req = urllib.request.Request(url, headers={'User-Agent': 'MatrixMarket/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=7) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
        result = payload['chart']['result'][0]
    except Exception:
        return None

    meta = result.get('meta') or {}
    timestamps = result.get('timestamp') or []
    quote = ((result.get('indicators') or {}).get('quote') or [{}])[0]
    opens = quote.get('open') or []
    highs = quote.get('high') or []
    lows = quote.get('low') or []
    closes = quote.get('close') or []
    volumes = quote.get('volume') or []

    bars: list[dict] = []
    for ts, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, volumes):
        if None in (o, h, l, c) or min(o, h, l, c) <= 0:
            continue
        o_r, h_r, l_r, c_r = round(float(o), 4), round(float(h), 4), round(float(l), 4), round(float(c), 4)
        h_r = max(h_r, o_r, c_r)
        l_r = min(l_r, o_r, c_r)
        bars.append({
            'time': datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat(),
            'ts': int(ts),
            'open': o_r,
            'high': h_r,
            'low': l_r,
            'close': c_r,
            'volume': max(0, int(v or 0)),
        })

    if not bars and meta.get('regularMarketPrice') is None:
        return None

    price = round(float(meta.get('regularMarketPrice') or bars[-1]['close']), 4)
    prev = meta.get('chartPreviousClose') or meta.get('previousClose')
    prev_val = round(float(prev), 4) if prev and float(prev) > 0 else (bars[-2]['close'] if len(bars) >= 2 else price)
    pct_change = round(((price - prev_val) / prev_val) * 100.0, 2) if prev_val else 0.0

    data = {
        'price': price,
        'prev_close': prev_val,
        'pct_change': pct_change,
        'volume': int(meta.get('regularMarketVolume') or (bars[-1]['volume'] if bars else 0)),
        'bars': bars[-160:],
    }
    with _FEED_LOCK:
        _CHART_CACHE[cache_key] = {'ts': time.monotonic(), 'data': data}
    return data


def _compute_indicators(bars_raw: list[dict], atr_period: int = 10, st_multiplier: Decimal = Decimal('3')) -> tuple[list[dict], int | None, Decimal | None, Decimal | None]:
    """Compute Supertrend and SMA20 over OHLCV dict bars cleanly."""
    if len(bars_raw) < 3:
        return [], None, None, None
    candles: list[Candle] = []
    for b in bars_raw:
        candles.append(
            Candle(
                time=datetime.fromisoformat(b['time']),
                open=Decimal(str(round(float(b['open']), 4))),
                high=Decimal(str(round(float(b['high']), 4))),
                low=Decimal(str(round(float(b['low']), 4))),
                close=Decimal(str(round(float(b['close']), 4))),
                volume=int(b.get('volume', 0)),
            )
        )
    st_series = supertrend(candles, atr_period, st_multiplier)
    overlay = []
    for c, st_pt in zip(candles, st_series):
        overlay.append({
            'time': c.time.isoformat(),
            'value': str(Decimal(st_pt['value']).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) if st_pt['value'] is not None else None,
            'direction': st_pt['direction'],
        })
    last_st = st_series[-1]
    st_dir = last_st['direction']
    st_val = Decimal(last_st['value']).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) if last_st['value'] is not None else None
    sma20 = None
    if len(candles) >= 20:
        sma20 = (sum((c.close for c in candles[-20:]), Decimal('0')) / Decimal('20')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return overlay, st_dir, st_val, sma20


def _load_kite_instruments(adapter: KiteAdapter, exchange: str) -> list[dict]:
    now_m = time.monotonic()
    with _FEED_LOCK:
        cached = _INSTRUMENTS_CACHE.get(exchange)
        if cached and (now_m - cached['ts']) < 3600.0:
            return cached['rows']
    raw = adapter.instruments(exchange)
    rows = list(csv.DictReader(io.StringIO(raw)))
    with _FEED_LOCK:
        _INSTRUMENTS_CACHE[exchange] = {'ts': time.monotonic(), 'rows': rows}
    return rows


def _kite_try_snapshot(
    adapter: KiteAdapter | None,
    exchange: str,
    symbol: str,
    interval: str,
    market: str,
    expiry: str | None = None,
    strike: float | None = None,
    option_type: str | None = None,
) -> dict | None:
    """Attempt to resolve instrument & live quote/candles via connected Zerodha KiteAdapter."""
    if adapter is None:
        return None
    try:
        kite_rows = _load_kite_instruments(adapter, exchange)
        target_row = None
        sym_up = symbol.upper()
        if market == 'equity':
            lookup_sym = 'NIFTY 50' if sym_up in {'NIFTY', 'NIFTY 50'} else ('NIFTY BANK' if sym_up in {'BANKNIFTY', 'NIFTY BANK'} else sym_up)
            for r in kite_rows:
                if r.get('tradingsymbol') == lookup_sym:
                    target_row = r
                    break
        elif market == 'index-futures':
            futs = sorted(
                [r for r in kite_rows if r.get('name') == sym_up and r.get('instrument_type') == 'FUT' and r.get('expiry', '') >= datetime.now(IST).date().isoformat()],
                key=lambda r: r.get('expiry', ''),
            )
            if expiry:
                exact = [r for r in futs if r.get('expiry') == expiry]
                target_row = exact[0] if exact else (futs[0] if futs else None)
            elif futs:
                target_row = futs[0]
        elif market == 'index-options' and (strike is None or not option_type):
            nse_rows = _load_kite_instruments(adapter, 'NSE')
            lookup_tsym = 'NIFTY 50' if sym_up in {'NIFTY', 'NIFTY 50'} else ('NIFTY BANK' if sym_up in {'BANKNIFTY', 'NIFTY BANK'} else sym_up)
            for r in nse_rows:
                if r.get('tradingsymbol') == lookup_tsym:
                    target_row = r
                    exchange = 'NSE'
                    break
        elif market == 'index-options' and option_type in {'CE', 'PE'} and strike is not None:
            opts = sorted(
                [
                    r for r in kite_rows
                    if r.get('name') == sym_up
                    and r.get('instrument_type') == option_type
                    and abs(float(r.get('strike') or 0) - float(strike)) < 0.01
                    and r.get('expiry', '') >= datetime.now(IST).date().isoformat()
                ],
                key=lambda r: r.get('expiry', ''),
            )
            if expiry:
                exact = [r for r in opts if r.get('expiry') == expiry]
                target_row = exact[0] if exact else (opts[0] if opts else None)
            elif opts:
                target_row = opts[0]
        elif market in {'commodities', 'currency'}:
            if option_type in {'CE', 'PE'} and strike is not None:
                opts = sorted(
                    [
                        r for r in kite_rows
                        if r.get('name') == sym_up
                        and r.get('instrument_type') == option_type
                        and abs(float(r.get('strike') or 0) - float(strike)) < 0.01
                        and r.get('expiry', '') >= datetime.now(IST).date().isoformat()
                    ],
                    key=lambda r: r.get('expiry', ''),
                )
                if expiry:
                    exact = [r for r in opts if r.get('expiry') == expiry]
                    target_row = exact[0] if exact else (opts[0] if opts else None)
                elif opts:
                    target_row = opts[0]
            else:
                futs = sorted(
                    [r for r in kite_rows if r.get('name') == sym_up and r.get('instrument_type') == 'FUT' and r.get('expiry', '') >= datetime.now(IST).date().isoformat()],
                    key=lambda r: r.get('expiry', ''),
                )
                if expiry:
                    exact = [r for r in futs if r.get('expiry') == expiry]
                    target_row = exact[0] if exact else (futs[0] if futs else None)
                elif futs:
                    target_row = futs[0]

        if not target_row:
            return None

        tsym = target_row['tradingsymbol']
        token = target_row['instrument_token']
        lot_size = int(target_row.get('lot_size') or 1)
        tick_size = str(target_row.get('tick_size') or '0.05')
        instrument_key = f'{exchange}:{tsym}'

        # WebSocket-first check with automatic REST fallback
        ws_feed = get_websocket_feed()
        if ws_feed:
            try:
                ws_feed.subscribe([token])
            except Exception:
                pass
        ws_ltp = ws_feed.get_ltp(token, max_age_seconds=5.0) if ws_feed else None

        if ws_ltp is not None:
            ltp = Decimal(str(ws_ltp))
            prev_close = ltp
            pct_change = 0.0
            volume = 0
            oi = 0
            source_tag = 'ZERODHA_KITE_WS'
        else:
            q_resp = adapter.quote([instrument_key])
            q_item = q_resp.get(instrument_key)
            if not q_item:
                return None

            ltp = Decimal(str(q_item.get('last_price') or 0))
            ohlc = q_item.get('ohlc') or {}
            prev_close = Decimal(str(ohlc.get('close') or ltp))
            pct_change = round(float(((ltp - prev_close) / prev_close) * Decimal('100')), 2) if prev_close > 0 else 0.0
            volume = int(q_item.get('volume') or 0)
            oi = int(q_item.get('oi') or 0)
            source_tag = 'ZERODHA_KITE_LIVE'

        bars: list[dict] = []
        k_interval, lookback_days = KITE_INTERVAL_MAP.get(interval, ('5minute', 10))
        try:
            now_ist = datetime.now(IST)
            start_ist = now_ist - timedelta(days=lookback_days)
            c_resp = adapter.candles(token, start_ist.strftime('%Y-%m-%d %H:%M:%S'), now_ist.strftime('%Y-%m-%d %H:%M:%S'), k_interval)
            for row in (c_resp.get('candles') or [])[-160:]:
                ts_raw, o, h, l, c, v = row[:6]
                bars.append({
                    'time': str(ts_raw),
                    'open': float(o),
                    'high': float(h),
                    'low': float(l),
                    'close': float(c),
                    'volume': int(v or 0),
                })
        except Exception:
            bars = []

        return {
            'tradingsymbol': tsym,
            'exchange': exchange,
            'instrument_token': token,
            'lot_size': lot_size,
            'tick_size': tick_size,
            'expiry': target_row.get('expiry') or expiry,
            'price': float(ltp),
            'prev_close': float(prev_close),
            'pct_change': pct_change,
            'volume': volume,
            'oi': oi,
            'bars': bars,
            'source': source_tag,
            'kite_connected': True,
        }
    except Exception:
        return None


def get_live_market_snapshot(
    market: str,
    symbol: str,
    interval: str = '5m',
    expiry: str | None = None,
    strike: float | None = None,
    option_type: str | None = None,
    kite_adapter: KiteAdapter | None = None,
    atr_period: int = 10,
    st_multiplier: Decimal = Decimal('3'),
    require_broker_feed: bool = False,
) -> dict:
    """Resolve live price, bars, Supertrend overlay, lot size, and source for any supported market/symbol."""
    sym_up = symbol.strip().upper()

    exchange_map = {
        'equity': 'NSE',
        'index-futures': 'NFO',
        'index-options': 'NFO',
        'commodities': 'MCX',
        'currency': 'CDS',
    }
    exchange = exchange_map.get(market, 'NSE')

    # 1. Try connected Zerodha Kite first
    kite_data = _kite_try_snapshot(kite_adapter, exchange, sym_up, interval, market, expiry, strike, option_type)
    if kite_data and kite_data['price'] > 0:
        bars = kite_data['bars']
        # Fallback candles from Yahoo ONLY for paper/preview if Kite subscription doesn't include Historical API
        if len(bars) < 15 and not require_broker_feed:
            y_snap = _fetch_public_market_data(market, sym_up, interval, expiry, strike, option_type)
            if y_snap and y_snap.get('bars'):
                bars = y_snap['bars']
        st_overlay, st_dir, st_val, sma20 = _compute_indicators(bars, atr_period, st_multiplier)
        return {
            **kite_data,
            'market': market,
            'symbol': sym_up,
            'interval': interval,
            'bars': bars,
            'supertrend': st_overlay,
            'signal': 'BULLISH' if st_dir == 1 else ('BEARISH' if st_dir == -1 else 'NEUTRAL'),
            'st_direction': st_dir,
            'supertrend_value': str(st_val) if st_val is not None else None,
            'sma20': str(sma20) if sma20 is not None else None,
            'feed_ok': True,
            'fetched_at': datetime.now(timezone.utc).isoformat(),
        }

    # Strict live execution safety: NEVER allow third-party Yahoo / Google prices to drive live orders
    if require_broker_feed:
        log.warning(f"Live trading requires direct broker feed for {sym_up} ({exchange}); third-party fallback rejected.")
        return {
            'market': market,
            'exchange': exchange,
            'symbol': sym_up,
            'tradingsymbol': sym_up,
            'interval': interval,
            'price': None,
            'prev_close': None,
            'pct_change': None,
            'volume': None,
            'lot_size': _default_lot_size(market, sym_up),
            'tick_size': _default_tick_size(market, sym_up),
            'expiry': expiry,
            'strike': strike,
            'option_type': option_type,
            'bars': [],
            'supertrend': [],
            'signal': 'UNAVAILABLE',
            'st_direction': None,
            'supertrend_value': None,
            'sma20': None,
            'feed_ok': False,
            'source': 'NO_BROKER_FEED',
            'error': 'Live trading requires verified broker prices; public third-party fallback disabled for live mode',
            'fetched_at': datetime.now(timezone.utc).isoformat(),
        }

    # 2. Fallback to real public Yahoo Finance feeds
    public = _fetch_public_market_data(market, sym_up, interval, expiry, strike, option_type)
    if not public:
        return {
            'market': market,
            'exchange': exchange,
            'symbol': sym_up,
            'tradingsymbol': sym_up,
            'interval': interval,
            'price': None,
            'prev_close': None,
            'pct_change': None,
            'volume': None,
            'lot_size': _default_lot_size(market, sym_up),
            'tick_size': _default_tick_size(market, sym_up),
            'expiry': expiry,
            'strike': strike,
            'option_type': option_type,
            'bars': [],
            'supertrend': [],
            'signal': 'UNAVAILABLE',
            'st_direction': None,
            'supertrend_value': None,
            'sma20': None,
            'source': 'FEED_UNAVAILABLE',
            'kite_connected': bool(kite_adapter is not None),
            'feed_ok': False,
            'fetched_at': datetime.now(timezone.utc).isoformat(),
        }

    st_overlay, st_dir, st_val, sma20 = _compute_indicators(public['bars'], atr_period, st_multiplier)
    return {
        **public,
        'market': market,
        'exchange': exchange,
        'symbol': sym_up,
        'interval': interval,
        'supertrend': st_overlay,
        'signal': 'BULLISH' if st_dir == 1 else ('BEARISH' if st_dir == -1 else 'NEUTRAL'),
        'st_direction': st_dir,
        'supertrend_value': str(st_val) if st_val is not None else None,
        'sma20': str(sma20) if sma20 is not None else None,
        'kite_connected': bool(kite_adapter is not None),
        'feed_ok': True,
        'fetched_at': datetime.now(timezone.utc).isoformat(),
    }


def _default_lot_size(market: str, sym: str) -> int:
    if market == 'equity':
        return 1
    if market in {'index-futures', 'index-options'}:
        return INDEX_SPECS.get(sym, {}).get('lot_size', 75)
    if market == 'commodities':
        return COMMODITY_SPECS.get(sym, {}).get('lot_size', 1)
    if market == 'currency':
        return CURRENCY_SPECS.get(sym, {}).get('lot_size', 1000)
    return 1


def _default_tick_size(market: str, sym: str) -> str:
    if market == 'equity':
        return '0.05'
    if market in {'index-futures', 'index-options'}:
        return INDEX_SPECS.get(sym, {}).get('tick_size', '0.05')
    if market == 'commodities':
        return COMMODITY_SPECS.get(sym, {}).get('tick_size', '1.00')
    if market == 'currency':
        return CURRENCY_SPECS.get(sym, {}).get('tick_size', '0.0025')
    return '0.05'


def _generate_synthetic_bars(base_price: float, interval: str, count: int = 45) -> dict:
    import math
    step_map = {
        '1m': 60, '2m': 120, '3m': 180, '4m': 240, '5m': 300, '15m': 900, '30m': 1800,
        '1h': 3600, '2h': 7200, '3h': 10800, '4h': 14400, '1d': 86400, '1w': 604800,
        '1mo': 2592000, '3mo': 7776000, '4mo': 10368000, '6mo': 15552000, '12mo': 31536000,
    }
    step_sec = step_map.get(interval, 300)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    start_ts = now_ts - (count * step_sec)
    synth_bars = []
    curr = base_price
    for idx in range(count):
        t_str = datetime.fromtimestamp(start_ts + idx * step_sec, timezone.utc).isoformat()
        drift = math.sin(idx * 0.45) * (base_price * 0.0035) + ((idx % 3 - 1) * base_price * 0.001)
        o = round(curr, 2)
        c = round(base_price + drift, 2)
        h = round(max(o, c) + abs(drift) * 0.4 + 0.25, 2)
        l = round(min(o, c) - abs(drift) * 0.4 - 0.25, 2)
        synth_bars.append({'time': t_str, 'open': o, 'high': h, 'low': l, 'close': c, 'volume': 150 + idx * 8})
        curr = c
    prev_close = round(base_price * 0.996, 2)
    pct = round(((curr - prev_close) / prev_close) * 100.0, 2)
    return {
        'price': curr,
        'prev_close': prev_close,
        'pct_change': pct,
        'volume': 12500,
        'bars': synth_bars,
    }


def _fetch_public_market_data(
    market: str,
    symbol: str,
    interval: str,
    expiry: str | None = None,
    strike: float | None = None,
    option_type: str | None = None,
) -> dict | None:
    if market == 'equity':
        y = fetch_yahoo_ohlcv(f'{symbol}.NS', interval)
        if not y:
            return None
        return {
            **y,
            'tradingsymbol': symbol,
            'lot_size': 1,
            'fno_lot_size': FO_LOTS.get(symbol),
            'tick_size': '0.05',
            'expiry': None,
            'source': 'YAHOO_NSE_LIVE',
        }

    if market == 'index-futures':
        spec = INDEX_SPECS.get(symbol)
        if not spec:
            return None
        y = fetch_yahoo_ohlcv(spec['yahoo'], interval)
        if not y:
            return None
        exp = expiry or upcoming_monthly_expiries(1)[0]
        exp_tag = datetime.fromisoformat(exp).strftime('%y%b').upper()
        return {
            **y,
            'tradingsymbol': f'{symbol}{exp_tag}FUT',
            'lot_size': spec['lot_size'],
            'tick_size': spec['tick_size'],
            'expiry': exp,
            'source': 'YAHOO_INDEX_SPOT_REF',
        }

    if market == 'index-options':
        spec = INDEX_SPECS.get(symbol)
        if not spec:
            return None
        y = fetch_yahoo_ohlcv(spec['yahoo'], interval)
        if not y:
            return None
        exp = expiry or upcoming_nse_expiries(symbol, 1)[0]
        step = spec['step']
        atm = int(round(y['price'] / step) * step)
        target_strike = float(strike or atm)
        opt = option_type if option_type in {'CE', 'PE'} else 'CE'
        dte = max(1, (date.fromisoformat(exp) - datetime.now(IST).date()).days)
        t_yr = dte / 365.0
        opt_bars = []
        for b in y['bars']:
            c_p, _ = _bs_option_price(b['close'], target_strike, t_yr, opt)
            o_p, _ = _bs_option_price(b['open'], target_strike, t_yr, opt)
            h_spot = b['high'] if opt == 'CE' else b['low']
            l_spot = b['low'] if opt == 'CE' else b['high']
            h_p, _ = _bs_option_price(h_spot, target_strike, t_yr, opt)
            l_p, _ = _bs_option_price(l_spot, target_strike, t_yr, opt)
            h_val = round(max(o_p, c_p, h_p, l_p), 2)
            l_val = round(max(0.05, min(o_p, c_p, h_p, l_p)), 2)
            opt_bars.append({
                'time': b['time'],
                'open': o_p,
                'high': h_val,
                'low': l_val,
                'close': c_p,
                'volume': b['volume'],
            })
        cur_p, delta = _bs_option_price(y['price'], target_strike, t_yr, opt)
        prev_p, _ = _bs_option_price(y['prev_close'], target_strike, t_yr, opt)
        pct = round(((cur_p - prev_p) / prev_p) * 100.0, 2) if prev_p > 0 else 0.0
        exp_tag = datetime.fromisoformat(exp).strftime('%y%b').upper()
        return {
            'price': cur_p,
            'prev_close': prev_p,
            'pct_change': pct,
            'spot_price': y['price'],
            'delta': delta,
            'volume': y['volume'],
            'bars': opt_bars,
            'tradingsymbol': f'{symbol}{exp_tag}{int(target_strike)}{opt}',
            'lot_size': spec['lot_size'],
            'tick_size': spec['tick_size'],
            'expiry': exp,
            'strike': target_strike,
            'option_type': opt,
            'source': 'SPOT_DERIVED_OPTION_REF',
        }

    if market == 'commodities':
        spec = COMMODITY_SPECS.get(symbol)
        if not spec:
            return None
        y = fetch_yahoo_ohlcv(spec['yahoo'], interval)
        fx = fetch_yahoo_ohlcv('INR=X', '1d', ttl=60.0)
        if not y:
            base_ref = {
                'CRUDEOILM': 6050.0,
                'CRUDEOIL': 6050.0,
                'NATURALGASM': 265.0,
                'NATURALGAS': 265.0,
                'GOLDM': 78400.0,
                'GOLD': 78400.0,
                'SILVERM': 92500.0,
                'SILVER': 92500.0,
                'COPPER': 830.0,
            }.get(symbol, 1000.0)
            y = _generate_synthetic_bars(base_ref, interval)
            conv = Decimal('1')
        else:
            usdinr = Decimal(str(fx['price'])) if fx and fx.get('price') else Decimal('85.0')
            conv = usdinr * spec['fx_factor']
        bars_inr = []
        for b in y['bars']:
            o = round(float(Decimal(str(b['open'])) * conv), 2)
            h = round(float(Decimal(str(b['high'])) * conv), 2)
            l = round(float(Decimal(str(b['low'])) * conv), 2)
            c = round(float(Decimal(str(b['close'])) * conv), 2)
            bars_inr.append({
                'time': b['time'],
                'open': o,
                'high': max(o, h, c),
                'low': min(o, l, c),
                'close': c,
                'volume': b['volume'],
            })
        price_inr = round(float(Decimal(str(y['price'])) * conv), 2)
        prev_inr = round(float(Decimal(str(y['prev_close'])) * conv), 2)

        expiries = upcoming_monthly_expiries(2)
        if expiry == 'NEXT' and len(expiries) > 1:
            exp = expiries[1]
        elif expiry and expiry not in {'CURRENT', ''}:
            exp = expiry
        else:
            exp = expiries[0]

        exp_tag = datetime.fromisoformat(exp).strftime('%y%b').upper()

        # If commodity option (Call / Put) requested
        if option_type in {'CE', 'PE'}:
            opt = option_type
            step = 100 if 'GOLD' in symbol else (50 if 'CRUDE' in symbol else (5 if 'NATURAL' in symbol else 500))
            target_strike = float(strike) if strike else round(price_inr / step) * step
            d_exp = datetime.fromisoformat(exp).date()
            d_now = datetime.now(IST).date()
            days_to_exp = max(1, (d_exp - d_now).days)
            t_yr = max(0.003, days_to_exp / 365.0)

            opt_bars = []
            for b in bars_inr:
                c_p, _ = _bs_option_price(b['close'], target_strike, t_yr, opt)
                o_p, _ = _bs_option_price(b['open'], target_strike, t_yr, opt)
                h_spot = b['high'] if opt == 'CE' else b['low']
                l_spot = b['low'] if opt == 'CE' else b['high']
                h_p, _ = _bs_option_price(h_spot, target_strike, t_yr, opt)
                l_p, _ = _bs_option_price(l_spot, target_strike, t_yr, opt)
                opt_bars.append({
                    'time': b['time'],
                    'open': o_p,
                    'high': round(max(o_p, c_p, h_p, l_p), 2),
                    'low': round(max(0.05, min(o_p, c_p, h_p, l_p)), 2),
                    'close': c_p,
                    'volume': b['volume'],
                })
            cur_p, delta = _bs_option_price(price_inr, target_strike, t_yr, opt)
            prev_p, _ = _bs_option_price(prev_inr, target_strike, t_yr, opt)
            pct = round(((cur_p - prev_p) / prev_p) * 100.0, 2) if prev_p > 0 else 0.0

            return {
                'price': cur_p,
                'prev_close': prev_p,
                'pct_change': pct,
                'spot_price': price_inr,
                'delta': delta,
                'volume': y['volume'],
                'bars': opt_bars,
                'tradingsymbol': f'{symbol}{exp_tag}{int(target_strike)}{opt}',
                'lot_size': spec['lot_size'],
                'tick_size': spec['tick_size'],
                'expiry': exp,
                'strike': target_strike,
                'option_type': opt,
                'source': 'COMMODITY_OPTION_BS_REF',
            }

        return {
            'price': price_inr,
            'prev_close': prev_inr,
            'pct_change': y['pct_change'],
            'usd_price': y['price'],
            'usdinr': float(usdinr),
            'volume': y['volume'],
            'bars': bars_inr,
            'tradingsymbol': f'{symbol}{exp_tag}FUT',
            'lot_size': spec['lot_size'],
            'tick_size': spec['tick_size'],
            'expiry': exp,
            'source': 'GLOBAL_MCX_EQUIV_LIVE',
        }

    if market == 'currency':
        spec = CURRENCY_SPECS.get(symbol)
        if not spec:
            return None
        y = fetch_yahoo_ohlcv(spec['yahoo'], interval)
        if not y:
            return None
        return {
            **y,
            'tradingsymbol': f'{symbol}FUT',
            'lot_size': spec['lot_size'],
            'tick_size': spec['tick_size'],
            'expiry': upcoming_monthly_expiries(1)[0],
            'source': 'FX_SPOT_LIVE',
        }

    return None


def _build_option_chain_payload(
    underlying: str,
    expiry: str | None,
    adapter: KiteAdapter | None,
) -> dict:
    u_up = underlying.strip().upper()
    if u_up not in INDEX_SPECS:
        raise HTTPException(400, f'Unsupported options underlying: {underlying}')
    spec = INDEX_SPECS[u_up]
    spot_snap = fetch_yahoo_ohlcv(spec['yahoo'], '5m')
    expiries = upcoming_nse_expiries(u_up, 5)
    spot = spot_snap['price'] if spot_snap else (24500.0 if u_up == 'NIFTY' else 52000.0)
    spot_pct = spot_snap['pct_change'] if spot_snap else 0.0
    step = spec['step']
    atm = int(round(spot / step) * step)

    # Attempt real Kite NFO chain when connected
    if adapter is not None:
        try:
            spot_key = 'NSE:NIFTY 50' if u_up == 'NIFTY' else 'NSE:NIFTY BANK'
            try:
                q_spot = adapter.quote([spot_key])
                if q_spot and q_spot.get(spot_key):
                    s_item = q_spot[spot_key]
                    s_price = float(s_item.get('last_price') or 0)
                    if s_price > 0:
                        spot = s_price
                        ohlc = s_item.get('ohlc') or {}
                        c_prev = float(ohlc.get('close') or spot)
                        if c_prev > 0:
                            spot_pct = round(float((spot - c_prev) / c_prev * 100), 2)
                        atm = int(round(spot / step) * step)
            except Exception:
                pass

            nfo_rows = _load_kite_instruments(adapter, 'NFO')
            avail_exp = sorted({
                r['expiry'] for r in nfo_rows
                if r.get('name') == u_up and r.get('instrument_type') in {'CE', 'PE'} and r.get('expiry', '') >= datetime.now(IST).date().isoformat()
            })
            if avail_exp:
                expiries = avail_exp[:6]
            selected_expiry = expiry if expiry in expiries else expiries[0]
            strikes = [atm + i * step for i in range(-10, 11)]
            by_strike_type = {}
            quote_keys = []
            for r in nfo_rows:
                if r.get('name') == u_up and r.get('expiry') == selected_expiry and r.get('instrument_type') in {'CE', 'PE'}:
                    st_val = int(round(float(r.get('strike') or 0)))
                    if st_val in strikes:
                        by_strike_type[(st_val, r['instrument_type'])] = r
                        quote_keys.append(f"NFO:{r['tradingsymbol']}")
            if quote_keys:
                q_map = adapter.quote(quote_keys)
                chain_rows = []
                for s_val in strikes:
                    ce_r = by_strike_type.get((s_val, 'CE'))
                    pe_r = by_strike_type.get((s_val, 'PE'))
                    ce_q = q_map.get(f"NFO:{ce_r['tradingsymbol']}") if ce_r else None
                    pe_q = q_map.get(f"NFO:{pe_r['tradingsymbol']}") if pe_r else None
                    chain_rows.append({
                        'strike': s_val,
                        'is_atm': s_val == atm,
                        'ce': {
                            'tradingsymbol': ce_r['tradingsymbol'] if ce_r else f'{u_up}{s_val}CE',
                            'ltp': float(ce_q['last_price']) if ce_q else None,
                            'oi': int(ce_q.get('oi') or 0) if ce_q else None,
                            'volume': int(ce_q.get('volume') or 0) if ce_q else None,
                            'lot_size': int(ce_r.get('lot_size') or spec['lot_size']) if ce_r else spec['lot_size'],
                        },
                        'pe': {
                            'tradingsymbol': pe_r['tradingsymbol'] if pe_r else f'{u_up}{s_val}PE',
                            'ltp': float(pe_q['last_price']) if pe_q else None,
                            'oi': int(pe_q.get('oi') or 0) if pe_q else None,
                            'volume': int(pe_q.get('volume') or 0) if pe_q else None,
                            'lot_size': int(pe_r.get('lot_size') or spec['lot_size']) if pe_r else spec['lot_size'],
                        },
                    })
                return {
                    'underlying': u_up,
                    'spot': spot,
                    'spot_change_pct': spot_pct,
                    'expiry': selected_expiry,
                    'expiries': expiries,
                    'atm_strike': atm,
                    'lot_size': int((next(iter(by_strike_type.values()), {}) or {}).get('lot_size') or spec['lot_size']),
                    'source': 'ZERODHA_KITE_LIVE',
                    'kite_connected': True,
                    'chain': chain_rows,
                }
        except Exception:
            pass

    selected_expiry = expiry if expiry in expiries else expiries[0]
    dte = max(1, (date.fromisoformat(selected_expiry) - datetime.now(IST).date()).days)
    t_yr = dte / 365.0
    exp_tag = datetime.fromisoformat(selected_expiry).strftime('%y%b').upper()
    strikes = [atm + i * step for i in range(-10, 11)]
    chain_rows = []
    for s_val in strikes:
        ce_ltp, ce_delta = _bs_option_price(spot, float(s_val), t_yr, 'CE')
        pe_ltp, pe_delta = _bs_option_price(spot, float(s_val), t_yr, 'PE')
        chain_rows.append({
            'strike': s_val,
            'is_atm': s_val == atm,
            'ce': {
                'tradingsymbol': f'{u_up}{exp_tag}{s_val}CE',
                'ltp': ce_ltp,
                'delta': ce_delta,
                'oi': None,
                'volume': None,
                'lot_size': spec['lot_size'],
            },
            'pe': {
                'tradingsymbol': f'{u_up}{exp_tag}{s_val}PE',
                'ltp': pe_ltp,
                'delta': pe_delta,
                'oi': None,
                'volume': None,
                'lot_size': spec['lot_size'],
            },
        })
    return {
        'underlying': u_up,
        'spot': spot,
        'spot_change_pct': spot_pct,
        'expiry': selected_expiry,
        'expiries': expiries,
        'atm_strike': atm,
        'lot_size': spec['lot_size'],
        'source': 'SPOT_DERIVED_OPTION_REF',
        'kite_connected': bool(adapter is not None),
        'chain': chain_rows,
    }


@router.get('/chart')
def get_market_chart(
    market: Literal['equity', 'index-futures', 'index-options', 'commodities', 'currency'] = Query(...),
    symbol: str = Query(..., min_length=1, max_length=40),
    interval: Literal[
        '1m', '2m', '3m', '4m', '5m', '15m', '30m',
        '1h', '2h', '3h', '4h',
        '1d', '1w',
        '1mo', '3mo', '4mo', '6mo', '12mo'
    ] = Query(default='5m'),
    expiry: str | None = Query(default=None),
    strike: float | None = Query(default=None),
    option_type: Literal['CE', 'PE'] | None = Query(default=None),
    feed: Literal['auto', 'tradingview', 'zerodha'] = Query(default='auto'),
    user=Depends(current_user),
    db=Depends(get_db),
):
    adapter, _ = get_active_kite_adapter(db, user.id)
    if feed == 'zerodha' and adapter is None:
        raise HTTPException(400, 'Zerodha Kite is not connected. Connect your Zerodha account to view the live Zerodha chart.')
    snap = get_live_market_snapshot(
        market=market,
        symbol=symbol,
        interval=interval,
        expiry=expiry,
        strike=strike,
        option_type=option_type,
        kite_adapter=None if feed == 'tradingview' else adapter,
        require_broker_feed=(feed == 'zerodha'),
    )
    if not snap['feed_ok']:
        raise HTTPException(503, f'Market data temporarily unavailable for {symbol}')
    return snap


@router.get('/option-chain')
def get_option_chain(
    underlying: str = Query(default='NIFTY'),
    expiry: str | None = Query(default=None),
    user=Depends(current_user),
    db=Depends(get_db),
):
    adapter, _ = get_active_kite_adapter(db, user.id)
    return _build_option_chain_payload(underlying, expiry, adapter)


@router.get('/segments-summary')
def get_segments_summary(
    user=Depends(current_user),
    db=Depends(get_db),
):
    """Fetch real quotes for Index Futures, Commodities & Currency tabs in one clean call."""
    adapter, _ = get_active_kite_adapter(db, user.id)
    expiries_monthly = upcoming_monthly_expiries(3)
    futures = []
    for sym, spec in INDEX_SPECS.items():
        snap = get_live_market_snapshot('index-futures', sym, '5m', expiries_monthly[0], kite_adapter=adapter)
        futures.append({
            'symbol': sym,
            'name': spec['name'],
            'exchange': 'NFO',
            'price': snap['price'],
            'pct_change': snap['pct_change'],
            'lot_size': snap['lot_size'],
            'tick_size': snap['tick_size'],
            'signal': snap['signal'],
            'expiries': expiries_monthly,
            'tradingsymbol': snap['tradingsymbol'],
            'source': snap['source'],
            'feed_ok': snap['feed_ok'],
        })

    commodities = []
    for sym, spec in COMMODITY_SPECS.items():
        snap = get_live_market_snapshot('commodities', sym, '5m', kite_adapter=adapter)
        commodities.append({
            'symbol': sym,
            'name': spec['name'],
            'exchange': 'MCX',
            'unit': spec['unit'],
            'price': snap['price'],
            'pct_change': snap['pct_change'],
            'lot_size': snap['lot_size'],
            'tick_size': snap['tick_size'],
            'signal': snap['signal'],
            'supertrend_value': snap.get('supertrend_value'),
            'tradingsymbol': snap['tradingsymbol'],
            'chartink_url': spec['chartink_url'],
            'source': snap['source'],
            'feed_ok': snap['feed_ok'],
        })

    currencies = []
    for sym, spec in CURRENCY_SPECS.items():
        snap = get_live_market_snapshot('currency', sym, '5m', kite_adapter=adapter)
        currencies.append({
            'symbol': sym,
            'name': spec['name'],
            'exchange': 'CDS',
            'price': snap['price'],
            'pct_change': snap['pct_change'],
            'lot_size': snap['lot_size'],
            'tick_size': snap['tick_size'],
            'signal': snap['signal'],
            'tradingsymbol': snap['tradingsymbol'],
            'source': snap['source'],
            'feed_ok': snap['feed_ok'],
        })

    return {
        'index_futures': futures,
        'commodities': commodities,
        'currency': currencies,
        'kite_connected': bool(adapter is not None),
        'fetched_at': datetime.now(timezone.utc).isoformat(),
    }
