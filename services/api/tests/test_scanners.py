import json
import pytest
from app.db import Record, TradingSession


def test_list_scanners_defaults(logged):
    res = logged.get('/api/scanners/commodities')
    assert res.status_code == 200
    data = res.json()
    assert 'commodities' in data
    symbols = [c['symbol'] for c in data['commodities']]
    assert 'CRUDEOIL' in symbols
    assert 'NATURALGAS' in symbols
    assert 'GOLD' in symbols
    assert 'SILVER' in symbols
    assert symbols.index('CRUDEOIL') < symbols.index('NATURALGAS') < symbols.index('GOLD') < symbols.index('SILVER')

    for c in data['commodities']:
        assert c['active'] is False
        assert c['status'] == 'STANDBY'
        assert c['signal'] == 'PAUSED'
        assert 'chartink_url' in c


def test_toggle_commodity_scanner(logged):
    # Toggle Crude Oil ON
    res = logged.post('/api/scanners/commodities/toggle', json={
        'symbol': 'CRUDEOIL',
        'active': True,
        'timeframe': '5m',
        'condition': 'supertrend_cross'
    })
    assert res.status_code == 200
    data = res.json()
    assert data['item']['active'] is True
    assert data['item']['status'] == 'SCANNING'
    assert data['item']['signal'] in {'BULLISH', 'BEARISH', 'NEUTRAL'}
    assert data['item']['last_evaluated'] is not None

    # Verify list reflects Crude Oil ON, Natural Gas, Gold & Silver still OFF
    res_list = logged.get('/api/scanners/commodities')
    items = {c['symbol']: c for c in res_list.json()['commodities']}
    assert items['CRUDEOIL']['active'] is True
    assert items['CRUDEOIL']['status'] == 'SCANNING'
    assert items['NATURALGAS']['active'] is False
    assert items['NATURALGAS']['status'] == 'STANDBY'
    assert items['GOLD']['active'] is False
    assert items['GOLD']['status'] == 'STANDBY'
    assert items['SILVER']['active'] is False

    # Toggle Natural Gas ON
    res_ng = logged.post('/api/scanners/commodities/toggle', json={
        'symbol': 'NATURALGAS',
        'active': True,
        'timeframe': '5m',
        'condition': 'supertrend_cross'
    })
    assert res_ng.status_code == 200
    assert res_ng.json()['item']['symbol'] == 'NATURALGAS'
    assert res_ng.json()['item']['active'] is True
    assert res_ng.json()['item']['status'] == 'SCANNING'

    # Toggle Crude Oil back OFF
    res_off = logged.post('/api/scanners/commodities/toggle', json={
        'symbol': 'CRUDEOIL',
        'active': False,
        'timeframe': '5m',
        'condition': 'supertrend_cross'
    })
    assert res_off.status_code == 200
    assert res_off.json()['item']['active'] is False
    assert res_off.json()['item']['status'] == 'STANDBY'


def test_scan_now_endpoint(logged):
    logged.post('/api/scanners/commodities/toggle', json={
        'symbol': 'GOLD',
        'active': True,
        'timeframe': '15m',
        'condition': 'supertrend_cross'
    })
    res = logged.post('/api/scanners/commodities/scan-now')
    assert res.status_code == 200
    data = res.json()
    assert 'scanned_at' in data
    items = {c['symbol']: c for c in data['commodities']}
    assert items['GOLD']['active'] is True
    assert items['GOLD']['status'] == 'SCANNING'


def test_scanner_user_isolation(client, users, logged):
    # User 1 sets Silver ON
    logged.post('/api/scanners/commodities/toggle', json={
        'symbol': 'SILVER',
        'active': True,
        'timeframe': '15m',
        'condition': 'supertrend_cross'
    })

    # Login as User 2
    login2 = client.post('/api/auth/login', json={'email': 'two@example.test', 'password': 'Correct-password-2'})
    assert login2.status_code == 200
    client.headers['x-csrf-token'] = login2.json()['csrf']

    # User 2 should have Silver OFF
    res2 = client.get('/api/scanners/commodities')
    items2 = {c['symbol']: c for c in res2.json()['commodities']}
    assert items2['SILVER']['active'] is False
    assert items2['SILVER']['status'] == 'STANDBY'


def test_positions_square_off_all_alias(logged, database, users):
    u1, _ = users
    with database.begin() as db:
        s1 = TradingSession(
            user_id=u1,
            strategy_id='strat-1',
            state='RUNNING',
            snapshot='{}',
            data=json.dumps({'quantity': 50, 'realized': '0', 'unrealized': '500', 'fees': '20'})
        )
        db.add(s1)

    res = logged.post('/api/positions/square-off-all')
    assert res.status_code == 200
    data = res.json()
    assert data['requested'] == 1
    assert 'Exit requested' in data['message']


def test_nifty50_screener_offline_no_fake_prices(logged, monkeypatch):
    from app import nifty50
    nifty50.clear_quote_cache()
    monkeypatch.setattr(nifty50, 'fetch_symbol_quote', lambda sym, range_period='3mo', timeout=6.0: nifty50._offline_quote(sym))

    res = logged.get('/api/scanners/equity/nifty50')
    assert res.status_code == 200
    data = res.json()
    assert data['total'] == 50
    assert data['feed_status'] == 'OFFLINE'
    assert len(data['stocks']) == 50
    symbols = {s['symbol'] for s in data['stocks']}
    assert {'RELIANCE', 'GRASIM', 'ETERNAL', 'ICICIBANK', 'ADANIPORTS', 'M&M'}.issubset(symbols)
    for s in data['stocks']:
        assert s['close'] is None
        assert s['pct_change'] is None
        assert s['volume'] is None
        assert s['feed_ok'] is False
        assert s['chartink_url'].startswith('https://chartink.com/stocks/')


def test_nifty50_screener_live_toggle_and_all_at_once(client, users, logged, monkeypatch):
    from app import nifty50
    nifty50.clear_quote_cache()

    def fake_fetch(sym, range_period='3mo', timeout=6.0):
        return {
            'symbol': sym,
            'close': 3156.7 if sym == 'GRASIM' else 1500.0,
            'prev_close': 3169.7 if sym == 'GRASIM' else 1485.0,
            'pct_change': -0.41 if sym == 'GRASIM' else 1.01,
            'volume': 830476 if sym == 'GRASIM' else 1200000,
            'signal': 'BEARISH' if sym == 'GRASIM' else 'BULLISH',
            'supertrend_value': 3200.0 if sym == 'GRASIM' else 1450.0,
            'above_sma20': sym != 'GRASIM',
            'feed_ok': True,
        }

    monkeypatch.setattr(nifty50, 'fetch_symbol_quote', fake_fetch)

    res = logged.get('/api/scanners/equity/nifty50')
    assert res.status_code == 200
    payload = res.json()
    assert payload['feed_status'] == 'LIVE'
    by_sym = {s['symbol']: s for s in payload['stocks']}
    assert by_sym['GRASIM']['close'] == 3156.7
    assert by_sym['GRASIM']['pct_change'] == -0.41
    assert by_sym['GRASIM']['volume'] == 830476
    assert by_sym['GRASIM']['tracked'] is False

    # Single toggle + validation
    bad = logged.post('/api/scanners/equity/nifty50/toggle', json={'symbol': 'NOTREAL', 'tracked': True})
    assert bad.status_code == 400

    tog = logged.post('/api/scanners/equity/nifty50/toggle', json={'symbol': 'GRASIM', 'tracked': True})
    assert tog.status_code == 200
    assert tog.json()['tracked_symbols'] == ['GRASIM']

    # Bulk "all at once" scan
    bulk = logged.post('/api/scanners/equity/nifty50/all-at-once', json={'action': 'scan_all', 'refresh': False})
    assert bulk.status_code == 200
    bdata = bulk.json()
    assert bdata['scan_all_active'] is True
    assert len(bdata['tracked_symbols']) == 50
    assert bdata['summary']['live_count'] == 50
    assert bdata['summary']['gainers'] == 49
    assert bdata['summary']['losers'] == 1
    assert bdata['summary']['bullish'] == 49
    assert bdata['summary']['bearish'] == 1
    assert all(s['tracked'] is True for s in bdata['stocks'])

    # Cross-account isolation
    login2 = client.post('/api/auth/login', json={'email': 'two@example.test', 'password': 'Correct-password-2'})
    assert login2.status_code == 200
    client.headers['x-csrf-token'] = login2.json()['csrf']
    res2 = client.get('/api/scanners/equity/nifty50')
    assert res2.status_code == 200
    assert res2.json()['tracked_symbols'] == []
    assert res2.json()['scan_all_active'] is False


def test_all_fo_218_screener_toggle_and_all_at_once(client, users, logged, monkeypatch):
    from app import nifty50
    nifty50.clear_quote_cache()

    def fake_fetch(sym, range_period='3mo', timeout=6.0):
        return {
            'symbol': sym,
            'close': 1250.5 if sym == 'ABB' else 540.0,
            'prev_close': 1230.0 if sym == 'ABB' else 545.0,
            'pct_change': 1.67 if sym == 'ABB' else -0.92,
            'volume': 450000 if sym == 'ABB' else 910000,
            'signal': 'BULLISH' if sym == 'ABB' else 'BEARISH',
            'supertrend_value': 1200.0 if sym == 'ABB' else 560.0,
            'above_sma20': sym == 'ABB',
            'feed_ok': True,
        }

    monkeypatch.setattr(nifty50, 'fetch_symbol_quote', fake_fetch)

    res = logged.get('/api/scanners/equity/all_fo')
    assert res.status_code == 200
    data = res.json()
    assert data['total'] == 218
    assert data['universe'] == 'all_fo'
    assert data['chartink_screener_url'] == 'https://chartink.com/screener/all-f-o-1'
    assert data['feed_status'] == 'LIVE'
    by_sym = {s['symbol']: s for s in data['stocks']}
    assert len(by_sym) == 218
    assert by_sym['ABB']['lot_size'] == 125
    assert by_sym['IDEA']['lot_size'] == 71475
    assert by_sym['ABB']['close'] == 1250.5
    assert by_sym['ABB']['pct_change'] == 1.67

    tog = logged.post('/api/scanners/equity/all_fo/toggle', json={'symbol': 'WAAREEENER', 'tracked': True})
    assert tog.status_code == 200
    assert tog.json()['tracked_symbols'] == ['WAAREEENER']

    bulk = logged.post('/api/scanners/equity/all_fo/all-at-once', json={'action': 'scan_all', 'refresh': False})
    assert bulk.status_code == 200
    bdata = bulk.json()
    assert bdata['total'] == 218
    assert len(bdata['tracked_symbols']) == 218
    assert bdata['scan_all_active'] is True
    assert bdata['summary']['live_count'] == 218
    assert bdata['summary']['gainers'] == 1
    assert bdata['summary']['losers'] == 217
    assert bdata['summary']['bullish'] == 1
    assert bdata['summary']['bearish'] == 217
