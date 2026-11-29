"""Official NSE Nifty 50 constituent screener with live public Yahoo Finance (.NS) quotes
and causal daily Supertrend(10, 3) evaluation.

Strictly honors market-data honesty: never fabricates prices or volumes when upstream
feeds are offline or unreachable; unavailable quotes are returned as explicit None values.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
import threading
import time
import urllib.parse
import urllib.request

from .fo_universe import FO_218_CONSTITUENTS
from .nifty500_universe import NIFTY_500_CONSTITUENTS
from .indicators import supertrend
from .schemas import Candle

NIFTY_50_CONSTITUENTS = [
    {'symbol': 'ADANIENT', 'name': 'Adani Enterprises Ltd.', 'sector': 'Metals & Mining'},
    {'symbol': 'ADANIPORTS', 'name': 'Adani Ports and Special Economic Zone Ltd.', 'sector': 'Services'},
    {'symbol': 'APOLLOHOSP', 'name': 'Apollo Hospitals Enterprise Ltd.', 'sector': 'Healthcare'},
    {'symbol': 'ASIANPAINT', 'name': 'Asian Paints Ltd.', 'sector': 'Consumer Durables'},
    {'symbol': 'AXISBANK', 'name': 'Axis Bank Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'BSE', 'name': 'BSE Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'BAJAJ-AUTO', 'name': 'Bajaj Auto Ltd.', 'sector': 'Automobile and Auto Components'},
    {'symbol': 'BAJFINANCE', 'name': 'Bajaj Finance Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'BAJAJFINSV', 'name': 'Bajaj Finserv Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'BEL', 'name': 'Bharat Electronics Ltd.', 'sector': 'Capital Goods'},
    {'symbol': 'BHARTIARTL', 'name': 'Bharti Airtel Ltd.', 'sector': 'Telecommunication'},
    {'symbol': 'CIPLA', 'name': 'Cipla Ltd.', 'sector': 'Healthcare'},
    {'symbol': 'COALINDIA', 'name': 'Coal India Ltd.', 'sector': 'Oil Gas & Consumable Fuels'},
    {'symbol': 'DRREDDY', 'name': "Dr. Reddy's Laboratories Ltd.", 'sector': 'Healthcare'},
    {'symbol': 'EICHERMOT', 'name': 'Eicher Motors Ltd.', 'sector': 'Automobile and Auto Components'},
    {'symbol': 'ETERNAL', 'name': 'Eternal Ltd.', 'sector': 'Consumer Services'},
    {'symbol': 'GRASIM', 'name': 'Grasim Industries Ltd.', 'sector': 'Construction Materials'},
    {'symbol': 'HCLTECH', 'name': 'HCL Technologies Ltd.', 'sector': 'Information Technology'},
    {'symbol': 'HDFCBANK', 'name': 'HDFC Bank Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'HDFCLIFE', 'name': 'HDFC Life Insurance Company Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'HINDALCO', 'name': 'Hindalco Industries Ltd.', 'sector': 'Metals & Mining'},
    {'symbol': 'HINDUNILVR', 'name': 'Hindustan Unilever Ltd.', 'sector': 'Fast Moving Consumer Goods'},
    {'symbol': 'ICICIBANK', 'name': 'ICICI Bank Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'ITC', 'name': 'ITC Ltd.', 'sector': 'Fast Moving Consumer Goods'},
    {'symbol': 'INFY', 'name': 'Infosys Ltd.', 'sector': 'Information Technology'},
    {'symbol': 'INDIGO', 'name': 'InterGlobe Aviation Ltd.', 'sector': 'Services'},
    {'symbol': 'JSWSTEEL', 'name': 'JSW Steel Ltd.', 'sector': 'Metals & Mining'},
    {'symbol': 'JIOFIN', 'name': 'Jio Financial Services Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'KOTAKBANK', 'name': 'Kotak Mahindra Bank Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'LT', 'name': 'Larsen & Toubro Ltd.', 'sector': 'Construction'},
    {'symbol': 'M&M', 'name': 'Mahindra & Mahindra Ltd.', 'sector': 'Automobile and Auto Components'},
    {'symbol': 'MARUTI', 'name': 'Maruti Suzuki India Ltd.', 'sector': 'Automobile and Auto Components'},
    {'symbol': 'MAXHEALTH', 'name': 'Max Healthcare Institute Ltd.', 'sector': 'Healthcare'},
    {'symbol': 'NTPC', 'name': 'NTPC Ltd.', 'sector': 'Power'},
    {'symbol': 'NESTLEIND', 'name': 'Nestle India Ltd.', 'sector': 'Fast Moving Consumer Goods'},
    {'symbol': 'ONGC', 'name': 'Oil & Natural Gas Corporation Ltd.', 'sector': 'Oil Gas & Consumable Fuels'},
    {'symbol': 'POWERGRID', 'name': 'Power Grid Corporation of India Ltd.', 'sector': 'Power'},
    {'symbol': 'RELIANCE', 'name': 'Reliance Industries Ltd.', 'sector': 'Oil Gas & Consumable Fuels'},
    {'symbol': 'SBILIFE', 'name': 'SBI Life Insurance Company Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'SHRIRAMFIN', 'name': 'Shriram Finance Ltd.', 'sector': 'Financial Services'},
    {'symbol': 'SBIN', 'name': 'State Bank of India', 'sector': 'Financial Services'},
    {'symbol': 'SUNPHARMA', 'name': 'Sun Pharmaceutical Industries Ltd.', 'sector': 'Healthcare'},
    {'symbol': 'TCS', 'name': 'Tata Consultancy Services Ltd.', 'sector': 'Information Technology'},
    {'symbol': 'TATACONSUM', 'name': 'Tata Consumer Products Ltd.', 'sector': 'Fast Moving Consumer Goods'},
    {'symbol': 'TMPV', 'name': 'Tata Motors Passenger Vehicles Ltd.', 'sector': 'Automobile and Auto Components'},
    {'symbol': 'TATASTEEL', 'name': 'Tata Steel Ltd.', 'sector': 'Metals & Mining'},
    {'symbol': 'TECHM', 'name': 'Tech Mahindra Ltd.', 'sector': 'Information Technology'},
    {'symbol': 'TITAN', 'name': 'Titan Company Ltd.', 'sector': 'Consumer Durables'},
    {'symbol': 'TRENT', 'name': 'Trent Ltd.', 'sector': 'Consumer Services'},
    {'symbol': 'ULTRACEMCO', 'name': 'UltraTech Cement Ltd.', 'sector': 'Construction Materials'},
]

NIFTY_50_SYMBOLS = {item['symbol'] for item in NIFTY_50_CONSTITUENTS}
NIFTY_50_SECTORS = {item['symbol']: item['sector'] for item in NIFTY_50_CONSTITUENTS}
FO_218_LOTS = {item['symbol']: item['lot_size'] for item in FO_218_CONSTITUENTS}

UNIVERSES = {
    'nifty50': {
        'label': 'Nifty 50',
        'constituents': [
            {**item, 'lot_size': FO_218_LOTS.get(item['symbol'])}
            for item in NIFTY_50_CONSTITUENTS
        ],
        'symbols': NIFTY_50_SYMBOLS,
        'record_kind': 'equity_nifty50_watchlist',
        'chartink_screener_url': 'https://chartink.com/screener/nifty-50-stocks',
    },
    'all_fo': {
        'label': 'All F&O',
        'constituents': [
            {
                **item,
                'sector': NIFTY_50_SECTORS.get(item['symbol'], 'NSE F&O'),
            }
            for item in FO_218_CONSTITUENTS
        ],
        'symbols': {item['symbol'] for item in FO_218_CONSTITUENTS},
        'record_kind': 'equity_all_fo_watchlist',
        'chartink_screener_url': 'https://chartink.com/screener/all-f-o-1',
    },
    'nifty500': {
        'label': 'Nifty 500',
        'constituents': [
            {
                **item,
                'lot_size': FO_218_LOTS.get(item['symbol']),
            }
            for item in NIFTY_500_CONSTITUENTS
        ],
        'symbols': {item['symbol'] for item in NIFTY_500_CONSTITUENTS},
        'record_kind': 'equity_nifty500_watchlist',
        'chartink_screener_url': 'https://chartink.com/screener/nifty-500-stocks',
    },
}

_CACHE_TTL_SECONDS = 45.0
_CACHE_LOCK = threading.Lock()
_CACHE_ENTRIES: dict[str, dict] = {}


def chartink_stock_url(symbol: str) -> str:
    """Build direct Chartink stock chart URL."""
    return f"https://chartink.com/stocks/{symbol.lower()}.html"


def _offline_quote(symbol: str) -> dict:
    return {
        'symbol': symbol,
        'close': None,
        'prev_close': None,
        'pct_change': None,
        'volume': None,
        'signal': 'UNAVAILABLE',
        'supertrend_value': None,
        'above_sma20': None,
        'feed_ok': False,
    }


def fetch_symbol_quote(symbol: str, range_period: str = '3mo', timeout: float = 6.0) -> dict:
    """Fetch real NSE daily chart & quote for a single symbol via Yahoo Finance (.NS).

    Returns explicit None fields when upstream data is missing or unreachable.
    """
    encoded = urllib.parse.quote(symbol, safe='')
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{encoded}.NS?range={range_period}&interval=1d'
    req = urllib.request.Request(url, headers={'User-Agent': 'MatrixMarket/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
        result = payload['chart']['result'][0]
    except Exception:
        return _offline_quote(symbol)

    meta = result.get('meta') or {}
    timestamps = result.get('timestamp') or []
    quote = ((result.get('indicators') or {}).get('quote') or [{}])[0]
    opens = quote.get('open') or []
    highs = quote.get('high') or []
    lows = quote.get('low') or []
    closes = quote.get('close') or []
    volumes = quote.get('volume') or []

    bars: list[Candle] = []
    valid_closes: list[Decimal] = []
    for ts, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, volumes):
        if None in (o, h, l, c) or c <= 0 or h <= 0 or l <= 0 or o <= 0:
            continue
        vol = max(0, int(v or 0))
        bars.append(
            Candle(
                time=datetime.fromtimestamp(int(ts), tz=timezone.utc),
                open=Decimal(str(round(float(o), 4))),
                high=Decimal(str(round(float(h), 4))),
                low=Decimal(str(round(float(l), 4))),
                close=Decimal(str(round(float(c), 4))),
                volume=vol,
            )
        )
        valid_closes.append(Decimal(str(round(float(c), 4))))

    raw_close = meta.get('regularMarketPrice')
    if raw_close is None and valid_closes:
        close_dec = valid_closes[-1]
    elif raw_close is not None:
        close_dec = Decimal(str(round(float(raw_close), 2)))
    else:
        return _offline_quote(symbol)

    raw_prev = meta.get('previousClose')
    if raw_prev is not None and float(raw_prev) > 0:
        prev_dec = Decimal(str(round(float(raw_prev), 2)))
    elif len(valid_closes) >= 2 and valid_closes[-2] > 0:
        prev_dec = valid_closes[-2]
    else:
        prev_dec = None

    if prev_dec is not None and prev_dec > 0:
        pct_dec = ((close_dec - prev_dec) / prev_dec * Decimal('100')).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
        pct_val = float(pct_dec)
    else:
        pct_val = None

    raw_vol = meta.get('regularMarketVolume')
    if raw_vol is None and bars:
        volume_val = bars[-1].volume
    elif raw_vol is not None:
        volume_val = max(0, int(raw_vol))
    else:
        volume_val = None

    signal = 'NEUTRAL'
    supertrend_val = None
    above_sma20 = None
    if len(bars) >= 15:
        try:
            st = supertrend(bars, 10, Decimal('3'))
            last_st = st[-1]
            if last_st['direction'] == 1:
                signal = 'BULLISH'
            elif last_st['direction'] == -1:
                signal = 'BEARISH'
            if last_st['value'] is not None:
                supertrend_val = float(Decimal(last_st['value']).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
        except Exception:
            signal = 'NEUTRAL'
    if len(valid_closes) >= 20:
        sma20 = sum(valid_closes[-20:], Decimal('0')) / Decimal('20')
        above_sma20 = close_dec > sma20

    return {
        'symbol': symbol,
        'close': float(close_dec.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)),
        'prev_close': float(prev_dec.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) if prev_dec is not None else None,
        'pct_change': pct_val,
        'volume': volume_val,
        'signal': signal,
        'supertrend_value': supertrend_val,
        'above_sma20': above_sma20,
        'feed_ok': True,
    }


def fetch_universe_quotes(universe: str = 'nifty50', force_refresh: bool = False) -> tuple[dict[str, dict], str, str]:
    """Fetch quotes concurrently for the requested equity universe, using a short TTL cache."""
    if universe not in UNIVERSES:
        raise KeyError(f'Unknown universe: {universe}')
    spec = UNIVERSES[universe]
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE_ENTRIES.get(universe)
        if not force_refresh and entry is not None and (now - entry['monotonic']) < _CACHE_TTL_SECONDS:
            return entry['quotes'], entry['fetched_at'], entry['feed_status']

    symbols = [c['symbol'] for c in spec['constituents']]
    with ThreadPoolExecutor(max_workers=24) as pool:
        results = list(pool.map(fetch_symbol_quote, symbols))

    quotes = {r['symbol']: r for r in results}
    live_count = sum(1 for r in results if r['feed_ok'])
    if live_count == len(symbols):
        feed_status = 'LIVE'
    elif live_count > 0:
        feed_status = 'PARTIAL'
    else:
        feed_status = 'OFFLINE'
    fetched_at = datetime.now(timezone.utc).isoformat()

    with _CACHE_LOCK:
        _CACHE_ENTRIES[universe] = {
            'quotes': quotes,
            'fetched_at': fetched_at,
            'feed_status': feed_status,
            'monotonic': time.monotonic(),
        }
    return quotes, fetched_at, feed_status


def fetch_all_nifty50_quotes(force_refresh: bool = False) -> tuple[dict[str, dict], str, str]:
    """Fetch quotes for all 50 Nifty constituents concurrently."""
    return fetch_universe_quotes('nifty50', force_refresh=force_refresh)


def clear_quote_cache():
    """Reset the in-memory equity quote cache (used in tests or manual invalidation)."""
    with _CACHE_LOCK:
        _CACHE_ENTRIES.clear()


def build_universe_rows(
    universe: str,
    quotes: dict[str, dict],
    tracked_symbols: set[str],
) -> list[dict]:
    """Combine static NSE constituents, live/offline quotes, and per-user watchlist flags."""
    if universe not in UNIVERSES:
        raise KeyError(f'Unknown universe: {universe}')
    rows = []
    for idx, stock in enumerate(UNIVERSES[universe]['constituents'], start=1):
        sym = stock['symbol']
        q = quotes.get(sym) or _offline_quote(sym)
        rows.append({
            'sr': idx,
            'name': stock['name'],
            'symbol': sym,
            'sector': stock['sector'],
            'lot_size': stock.get('lot_size'),
            'chartink_url': chartink_stock_url(sym),
            'close': q.get('close'),
            'prev_close': q.get('prev_close'),
            'pct_change': q.get('pct_change'),
            'volume': q.get('volume'),
            'signal': q.get('signal', 'UNAVAILABLE'),
            'supertrend_value': q.get('supertrend_value'),
            'above_sma20': q.get('above_sma20'),
            'feed_ok': bool(q.get('feed_ok')),
            'tracked': sym in tracked_symbols,
        })
    return rows


def build_nifty50_rows(
    quotes: dict[str, dict],
    tracked_symbols: set[str],
) -> list[dict]:
    """Build rows for the Nifty 50 universe."""
    return build_universe_rows('nifty50', quotes, tracked_symbols)
