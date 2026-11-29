"""Commodity and NSE Equity (Nifty 50 / All F&O) real-time scanners and technical signal monitors."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import select
from .schemas import Strict
from .db import Record, get_db
from .auth import current_user, writer, audit
from .nifty50 import (
    UNIVERSES,
    build_universe_rows,
    fetch_universe_quotes,
)

EquityUniverse = Literal['nifty50', 'all_fo', 'nifty500']

router = APIRouter(prefix='/api/scanners', tags=['Scanners'])

COMMODITIES_INFO = {
    'CRUDEOILM': {
        'symbol': 'CRUDEOILM',
        'name': 'Crude Oil Mini',
        'exchange': 'MCX',
        'segment': 'Energy',
        'unit': '10 BBL',
        'lot_size': 10,
        'tick_size': '1.00',
        'base_price': '6420.00',
        'chartink_url': 'https://chartink.com/stocks/crudeoil.html',
        'default_timeframe': '5m',
        'default_condition': 'supertrend_cross'
    },
    'NATURALGASM': {
        'symbol': 'NATURALGASM',
        'name': 'Natural Gas Mini',
        'exchange': 'MCX',
        'segment': 'Energy',
        'unit': '250 mmBtu',
        'lot_size': 250,
        'tick_size': '0.10',
        'base_price': '245.50',
        'chartink_url': 'https://chartink.com/stocks/naturalgas.html',
        'default_timeframe': '5m',
        'default_condition': 'supertrend_cross'
    },
    'GOLDM': {
        'symbol': 'GOLDM',
        'name': 'Gold Mini (100g)',
        'exchange': 'MCX',
        'segment': 'Precious Metals',
        'unit': '100 g',
        'lot_size': 10,
        'tick_size': '1.00',
        'base_price': '76500.00',
        'chartink_url': 'https://chartink.com/stocks/gold.html',
        'default_timeframe': '15m',
        'default_condition': 'supertrend_cross'
    },
    'SILVERM': {
        'symbol': 'SILVERM',
        'name': 'Silver Mini (5kg)',
        'exchange': 'MCX',
        'segment': 'Precious Metals',
        'unit': '5 KG',
        'lot_size': 5,
        'tick_size': '1.00',
        'base_price': '89400.00',
        'chartink_url': 'https://chartink.com/stocks/silver.html',
        'default_timeframe': '15m',
        'default_condition': 'supertrend_cross'
    },
    'CRUDEOIL': {
        'symbol': 'CRUDEOIL',
        'name': 'Crude Oil',
        'exchange': 'MCX',
        'segment': 'Energy',
        'unit': '100 BBL',
        'lot_size': 100,
        'tick_size': '1.00',
        'base_price': '6420.00',
        'chartink_url': 'https://chartink.com/stocks/crudeoil.html',
        'default_timeframe': '5m',
        'default_condition': 'supertrend_cross'
    },
    'NATURALGAS': {
        'symbol': 'NATURALGAS',
        'name': 'Natural Gas',
        'exchange': 'MCX',
        'segment': 'Energy',
        'unit': '1250 mmBtu',
        'lot_size': 1250,
        'tick_size': '0.10',
        'base_price': '245.50',
        'chartink_url': 'https://chartink.com/stocks/naturalgas.html',
        'default_timeframe': '5m',
        'default_condition': 'supertrend_cross'
    },
    'GOLD': {
        'symbol': 'GOLD',
        'name': 'Gold (1kg)',
        'exchange': 'MCX',
        'segment': 'Precious Metals',
        'unit': '1 KG',
        'lot_size': 1,
        'tick_size': '1.00',
        'base_price': '76500.00',
        'chartink_url': 'https://chartink.com/stocks/gold.html',
        'default_timeframe': '15m',
        'default_condition': 'supertrend_cross'
    },
    'SILVER': {
        'symbol': 'SILVER',
        'name': 'Silver (30kg)',
        'exchange': 'MCX',
        'segment': 'Precious Metals',
        'unit': '30 KG',
        'lot_size': 30,
        'tick_size': '1.00',
        'base_price': '89400.00',
        'chartink_url': 'https://chartink.com/stocks/silver.html',
        'default_timeframe': '15m',
        'default_condition': 'supertrend_cross'
    },
    'COPPER': {
        'symbol': 'COPPER',
        'name': 'Copper (2.5 MT)',
        'exchange': 'MCX',
        'segment': 'Base Metals',
        'unit': '2.5 MT',
        'lot_size': 2500,
        'tick_size': '0.05',
        'base_price': '830.00',
        'chartink_url': 'https://chartink.com/stocks/copper.html',
        'default_timeframe': '15m',
        'default_condition': 'supertrend_cross'
    }
}


class CommodityScanToggle(Strict):
    symbol: Literal['CRUDEOIL', 'NATURALGAS', 'GOLD', 'SILVER', 'COPPER', 'CRUDEOILM', 'NATURALGASM', 'GOLDM', 'SILVERM']
    active: bool
    timeframe: Literal[
        '1m', '2m', '3m', '4m', '5m', '15m', '30m',
        '1h', '2h', '3h', '4h',
        '1d', '1w',
        '1mo', '3mo', '4mo', '6mo', '12mo'
    ] = '5m'
    condition: Literal['supertrend_cross', 'volume_breakout', 'rsi_extreme'] = 'supertrend_cross'


class EquityWatchlistToggle(Strict):
    symbol: str
    tracked: bool


class EquityAllAtOnceRequest(Strict):
    action: Literal['scan_all', 'track_all', 'clear_all'] = 'scan_all'
    refresh: bool = True


def _get_user_record_payload(db, user_id: str, kind: str) -> dict:
    row = db.scalar(
        select(Record)
        .where(Record.user_id == user_id, Record.kind == kind)
        .order_by(Record.created.desc())
        .limit(1)
    )
    if not row:
        return {}
    try:
        return json.loads(row.payload)
    except Exception:
        return {}


def _save_user_record_payload(db, user_id: str, kind: str, state: dict):
    db.add(Record(user_id=user_id, kind=kind, payload=json.dumps(state)))


def get_user_commodity_scanners(db, user_id: str) -> dict:
    return _get_user_record_payload(db, user_id, 'commodity_scanners')


def save_user_commodity_scanners(db, user_id: str, state: dict):
    _save_user_record_payload(db, user_id, 'commodity_scanners', state)


def evaluate_scanner_signal(
    symbol: str,
    active: bool,
    timeframe: str,
    condition: str,
    kite_adapter=None,
) -> dict:
    info = COMMODITIES_INFO.get(symbol, {})
    if not active:
        return {
            'status': 'STANDBY',
            'active': False,
            'signal': 'PAUSED',
            'strength': 'None',
            'price': info.get('base_price', '0.00'),
            'indicator_value': 'N/A',
            'timeframe': timeframe,
            'condition': condition,
            'summary': f'Scanner is inactive. Toggle ON to enable real-time {condition.replace("_", " ")} monitoring on {timeframe}.',
            'last_evaluated': None
        }

    from .market_feed import get_live_market_snapshot
    now_utc = datetime.now(timezone.utc)
    snap = get_live_market_snapshot('commodities', symbol, timeframe, kite_adapter=kite_adapter)
    if not snap.get('feed_ok') or snap.get('price') is None:
        return {
            'status': 'SCANNING',
            'active': True,
            'signal': 'NEUTRAL',
            'strength': 'None',
            'price': None,
            'indicator_value': 'Feed unavailable',
            'timeframe': timeframe,
            'condition': condition,
            'summary': f'Waiting for live feed on {symbol} ({timeframe}).',
            'last_evaluated': now_utc.isoformat(),
        }

    price_val = Decimal(str(snap['price']))
    signal = snap.get('signal') if snap.get('signal') in {'BULLISH', 'BEARISH', 'NEUTRAL'} else 'NEUTRAL'
    st_val = snap.get('supertrend_value')
    indicator_label = f'Supertrend: {st_val}' if st_val else 'Supertrend: Warming up'
    summary = (
        f'{info.get("name", symbol)} trading at ₹{price_val:.2f} ({signal}) on {timeframe}.'
        + (f' Supertrend level ₹{st_val}.' if st_val else '')
    )
    return {
        'status': 'SCANNING',
        'active': True,
        'signal': signal,
        'strength': 'STRONG' if signal in {'BULLISH', 'BEARISH'} else 'MODERATE',
        'price': f'{price_val:.2f}',
        'indicator_value': indicator_label,
        'timeframe': timeframe,
        'condition': condition,
        'source': snap.get('source'),
        'summary': summary,
        'last_evaluated': now_utc.isoformat(),
    }


@router.get('/commodities')
def list_commodity_scanners(user=Depends(current_user), db=Depends(get_db)):
    from .market_feed import get_active_kite_adapter
    adapter, _ = get_active_kite_adapter(db, user.id)
    saved = get_user_commodity_scanners(db, user.id)
    results = []
    for symbol, meta in COMMODITIES_INFO.items():
        user_cfg = saved.get(symbol, {})
        active = user_cfg.get('active', False)
        timeframe = user_cfg.get('timeframe', meta['default_timeframe'])
        condition = user_cfg.get('condition', meta['default_condition'])
        evaluation = evaluate_scanner_signal(symbol, active, timeframe, condition, kite_adapter=adapter)
        results.append({
            **meta,
            **evaluation,
            'active': active,
            'timeframe': timeframe,
            'condition': condition
        })
    return {'commodities': results}


@router.post('/commodities/toggle')
def toggle_commodity_scanner(body: CommodityScanToggle, user=Depends(writer), db=Depends(get_db)):
    from .market_feed import get_active_kite_adapter
    adapter, _ = get_active_kite_adapter(db, user.id)
    saved = get_user_commodity_scanners(db, user.id)
    saved[body.symbol] = {
        'active': body.active,
        'timeframe': body.timeframe,
        'condition': body.condition,
        'updated_at': datetime.now(timezone.utc).isoformat()
    }
    save_user_commodity_scanners(db, user.id, saved)
    audit(db, user.id, 'COMMODITY_SCANNER_TOGGLED', {
        'symbol': body.symbol,
        'active': body.active,
        'timeframe': body.timeframe,
        'condition': body.condition
    })
    db.commit()

    evaluation = evaluate_scanner_signal(body.symbol, body.active, body.timeframe, body.condition, kite_adapter=adapter)
    meta = COMMODITIES_INFO.get(body.symbol, {})
    return {
        'message': f"Scan for {meta.get('name', body.symbol)} is now {'ACTIVE' if body.active else 'OFF'}.",
        'item': {
            **meta,
            **evaluation,
            'active': body.active,
            'timeframe': body.timeframe,
            'condition': body.condition
        }
    }


@router.post('/commodities/scan-now')
def scan_now(user=Depends(current_user), db=Depends(get_db)):
    from .market_feed import get_active_kite_adapter
    adapter, _ = get_active_kite_adapter(db, user.id)
    saved = get_user_commodity_scanners(db, user.id)
    results = []
    for symbol, meta in COMMODITIES_INFO.items():
        user_cfg = saved.get(symbol, {})
        active = user_cfg.get('active', False)
        timeframe = user_cfg.get('timeframe', meta['default_timeframe'])
        condition = user_cfg.get('condition', meta['default_condition'])
        evaluation = evaluate_scanner_signal(symbol, active, timeframe, condition, kite_adapter=adapter)
        results.append({
            **meta,
            **evaluation,
            'active': active,
            'timeframe': timeframe,
            'condition': condition
        })
    return {'commodities': results, 'scanned_at': datetime.now(timezone.utc).isoformat()}


@router.get('/equity/{universe}')
def get_equity_screener(
    universe: EquityUniverse = Path(...),
    refresh: bool = Query(default=False),
    user=Depends(current_user),
    db=Depends(get_db),
):
    spec = UNIVERSES[universe]
    from .market_feed import get_active_kite_adapter
    adapter, _ = get_active_kite_adapter(db, user.id)
    feed_source = 'NSE Constituent List · Yahoo Finance (.NS) Daily OHLCV'
    quotes = None
    fetched_at = datetime.now(timezone.utc).isoformat()
    feed_status = 'OFFLINE'

    if adapter is not None:
        try:
            kite_syms = [f'NSE:{s}' for s in spec['symbols']]
            q_map = adapter.quote(kite_syms)
            if q_map:
                quotes = {}
                for s in spec['symbols']:
                    k_key = f'NSE:{s}'
                    q_item = q_map.get(k_key)
                    if q_item and q_item.get('last_price'):
                        ltp = float(q_item.get('last_price') or 0)
                        ohlc = q_item.get('ohlc') or {}
                        c_prev = float(ohlc.get('close') or ltp)
                        pct = round(((ltp - c_prev) / c_prev * 100), 2) if c_prev > 0 else 0.0
                        vol = int(q_item.get('volume') or 0)
                        quotes[s] = {
                            'symbol': s,
                            'close': ltp,
                            'prev_close': c_prev,
                            'pct_change': pct,
                            'volume': vol,
                            'signal': 'BULLISH' if ltp >= c_prev else 'BEARISH',
                            'supertrend_value': None,
                            'above_sma20': ltp >= c_prev,
                            'feed_ok': True,
                        }
                    else:
                        quotes[s] = {
                            'symbol': s,
                            'close': None,
                            'prev_close': None,
                            'pct_change': None,
                            'volume': None,
                            'signal': 'UNAVAILABLE',
                            'supertrend_value': None,
                            'above_sma20': None,
                            'feed_ok': False,
                        }
                feed_status = 'LIVE'
                feed_source = 'Zerodha Kite Live Quotes (NSE)'
        except Exception:
            quotes = None

    if quotes is None:
        quotes, fetched_at, feed_status = fetch_universe_quotes(universe, force_refresh=refresh)

    state = _get_user_record_payload(db, user.id, spec['record_kind'])
    tracked = set(state.get('tracked_symbols', []))
    rows = build_universe_rows(universe, quotes, tracked)
    return {
        'universe': universe,
        'label': spec['label'],
        'chartink_screener_url': spec['chartink_screener_url'],
        'stocks': rows,
        'total': len(rows),
        'feed_status': feed_status,
        'source': feed_source,
        'fetched_at': fetched_at,
        'tracked_symbols': sorted(tracked),
        'scan_all_active': bool(state.get('scan_all_active', False)),
        'last_bulk_scan': state.get('last_bulk_scan'),
    }


@router.post('/equity/{universe}/toggle')
def toggle_equity_watchlist(
    body: EquityWatchlistToggle,
    universe: EquityUniverse = Path(...),
    user=Depends(writer),
    db=Depends(get_db),
):
    spec = UNIVERSES[universe]
    symbol = body.symbol.strip().upper()
    if symbol not in spec['symbols']:
        raise HTTPException(400, f'Unsupported {spec["label"]} symbol: {symbol}')

    state = _get_user_record_payload(db, user.id, spec['record_kind'])
    tracked = set(state.get('tracked_symbols', []))
    if body.tracked:
        tracked.add(symbol)
    else:
        tracked.discard(symbol)

    scan_all_active = len(tracked) == len(spec['constituents'])
    new_state = {
        **state,
        'tracked_symbols': sorted(tracked),
        'scan_all_active': scan_all_active,
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }
    _save_user_record_payload(db, user.id, spec['record_kind'], new_state)
    audit(db, user.id, 'EQUITY_WATCHLIST_TOGGLED', {
        'universe': universe,
        'symbol': symbol,
        'tracked': body.tracked,
    })
    db.commit()
    return {
        'universe': universe,
        'symbol': symbol,
        'tracked': body.tracked,
        'tracked_symbols': new_state['tracked_symbols'],
        'scan_all_active': scan_all_active,
    }


@router.post('/equity/{universe}/all-at-once')
def equity_all_at_once(
    body: EquityAllAtOnceRequest,
    universe: EquityUniverse = Path(...),
    user=Depends(writer),
    db=Depends(get_db),
):
    spec = UNIVERSES[universe]
    quotes, fetched_at, feed_status = fetch_universe_quotes(
        universe,
        force_refresh=bool(body.refresh and body.action == 'scan_all'),
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    if body.action == 'clear_all':
        tracked_list = []
        scan_all_active = False
        last_bulk_scan = None
    else:
        tracked_list = [c['symbol'] for c in spec['constituents']]
        scan_all_active = True
        last_bulk_scan = now_iso

    new_state = {
        'tracked_symbols': tracked_list,
        'scan_all_active': scan_all_active,
        'last_bulk_scan': last_bulk_scan,
        'updated_at': now_iso,
    }
    _save_user_record_payload(db, user.id, spec['record_kind'], new_state)
    audit(db, user.id, 'EQUITY_ALL_AT_ONCE', {
        'universe': universe,
        'action': body.action,
        'count': len(tracked_list),
        'feed_status': feed_status,
    })
    db.commit()

    rows = build_universe_rows(universe, quotes, set(tracked_list))
    live_rows = [r for r in rows if r['feed_ok']]
    gainers = sum(1 for r in live_rows if (r['pct_change'] or 0) > 0)
    losers = sum(1 for r in live_rows if (r['pct_change'] or 0) < 0)
    bullish = sum(1 for r in live_rows if r['signal'] == 'BULLISH')
    bearish = sum(1 for r in live_rows if r['signal'] == 'BEARISH')
    if body.action == 'clear_all':
        msg = f'Cleared {spec["label"]} watchlist selection.'
    elif feed_status == 'OFFLINE':
        msg = f'Selected all {len(rows)} {spec["label"]} stocks. Live NSE quote feed is offline.'
    else:
        msg = (
            f'Scanned all {len(rows)} {spec["label"]} stocks ({len(live_rows)} live): '
            f'{gainers} gainers, {losers} losers · {bullish} Supertrend Bullish.'
        )

    return {
        'universe': universe,
        'label': spec['label'],
        'chartink_screener_url': spec['chartink_screener_url'],
        'message': msg,
        'stocks': rows,
        'total': len(rows),
        'feed_status': feed_status,
        'source': 'NSE Constituent List · Yahoo Finance (.NS) Daily OHLCV',
        'fetched_at': fetched_at,
        'tracked_symbols': tracked_list,
        'scan_all_active': scan_all_active,
        'last_bulk_scan': last_bulk_scan,
        'summary': {
            'live_count': len(live_rows),
            'gainers': gainers,
            'losers': losers,
            'bullish': bullish,
            'bearish': bearish,
        },
    }
