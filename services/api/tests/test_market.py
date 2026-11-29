import hashlib
from datetime import datetime,timezone
from decimal import Decimal as D
import pytest
from app.market import import_master,postback_valid,match_ambiguous,exposure
RAW='instrument_token,tradingsymbol,exchange,segment,instrument_type,expiry,lot_size,tick_size\n123,TEST,NFO,NFO-OPT,CE,2026-12-01,7,0.05\n'
T=datetime(2026,11,9,tzinfo=timezone.utc)
def test_import_metadata_not_hardcoded():
    master=import_master(RAW,T,{'TEST':700})
    assert master.contracts['TEST'].lot_size==7
    master.contracts['TEST'].validate(14,D('100.05'),T)
    assert master.tokens['TEST']=='123'
    assert master.version==hashlib.sha256(RAW.encode()).hexdigest()
def test_unknown_freeze_inactive():
    assert not import_master(RAW,T,{}).contracts['TEST'].active
@pytest.mark.parametrize('raw',[RAW+RAW.splitlines()[1],RAW.replace('0.05','NaN'),RAW.replace(',7,',',0,'),'invalid'])
def test_bad_master(raw):
    with pytest.raises(ValueError):import_master(raw,T,{'TEST':700})
def test_postback_tampering():
    checksum=hashlib.sha256(b'orderstampsecret').hexdigest()
    assert postback_valid('order','stamp','secret',checksum)
    assert not postback_valid('other','stamp','secret',checksum)
def test_ambiguous_matching_never_retries():
    intent={'tag':'abc','tradingsymbol':'TEST','transaction_type':'BUY','quantity':7,'from_time':'10:00','to_time':'10:01'}
    order={**intent,'order_timestamp':'10:00:30'}
    assert match_ambiguous(intent,[order])['status']=='MATCHED'
    for orders in [[],[order,order]]:assert match_ambiguous(intent,orders)['status']=='MANUAL_INTERVENTION_REQUIRED'
def test_different_risk_models():
    assert exposure('CE','BUY',10,D('100'),D('20000'))['theoretical_max_loss']==D('1000')
    assert exposure('CE','SELL',10,D('100'),D('20000'))['theoretical_max_loss'] is None
    assert exposure('FUT','BUY',10,D('20000'),D('20000'))['approval_required']


def test_provenance_mixed_fallback_never_labeled_zerodha(monkeypatch):
    from app import market_feed
    monkeypatch.setattr(
        market_feed,
        '_kite_try_snapshot',
        lambda *a, **kw: {
            'tradingsymbol': 'RELIANCE',
            'exchange': 'NSE',
            'instrument_token': '738561',
            'lot_size': 1,
            'tick_size': '0.05',
            'expiry': None,
            'price': 1300.0,
            'prev_close': 1290.0,
            'pct_change': 0.78,
            'volume': 1000,
            'oi': 0,
            'bars': [],
            'source': 'ZERODHA_KITE_LIVE',
            'quote_source': 'ZERODHA_KITE_REST',
            'candles_source': 'UNAVAILABLE',
            'kite_connected': True,
        },
    )
    monkeypatch.setattr(
        market_feed,
        '_fetch_public_market_data',
        lambda *a, **kw: {
            'price': 1300.0,
            'prev_close': 1290.0,
            'pct_change': 0.78,
            'volume': 1000,
            'bars': [
                {'time': f'2026-11-29T09:{15+i:02d}:00+00:00', 'open': 1290.0, 'high': 1305.0, 'low': 1288.0, 'close': 1300.0, 'volume': 100}
                for i in range(20)
            ],
            'tradingsymbol': 'RELIANCE',
            'lot_size': 1,
            'tick_size': '0.05',
            'expiry': None,
            'source': 'YAHOO_NSE_LIVE',
        },
    )
    snap = market_feed.get_live_market_snapshot('equity', 'RELIANCE', require_broker_feed=False)
    assert snap['source_status'] == 'MIXED / FALLBACK'
    assert snap['source'] == 'ZERODHA_QUOTE_YAHOO_CANDLES_FALLBACK'
    assert snap['quote_source'] == 'ZERODHA_KITE_REST'
    assert snap['candles_source'] == 'YAHOO_FINANCE'


def test_commodity_synthetic_fallback_honest_and_no_unbound_error(monkeypatch):
    from app import market_feed
    monkeypatch.setattr(market_feed, 'fetch_yahoo_ohlcv', lambda *a, **kw: None)
    snap = market_feed.get_live_market_snapshot('commodities', 'GOLDM', require_broker_feed=False)
    assert snap['feed_ok'] is True
    assert snap['source_status'] == 'SYNTHETIC'
    assert snap['is_synthetic'] is True
    assert snap['source'] == 'SYNTHETIC_COMMODITY_REF'
    assert snap['usdinr'] == 85.0


def test_multifernet_key_rotation(monkeypatch):
    from cryptography.fernet import Fernet
    from app import brokers, config
    old_k = Fernet.generate_key().decode()
    new_k = Fernet.generate_key().decode()
    monkeypatch.setattr(config.settings, 'encryption_key', old_k)
    token_old = brokers.encrypt('secret-access-token')
    monkeypatch.setattr(config.settings, 'encryption_key', f'{new_k},{old_k}')
    assert brokers.decrypt(token_old) == 'secret-access-token'
    token_new = brokers.encrypt('new-access-token')
    assert brokers.decrypt(token_new) == 'new-access-token'
