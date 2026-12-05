from types import SimpleNamespace

import pytest

from app import market_feed


@pytest.mark.parametrize('market,exchange,kind,strike,option_type', [
    ('index-futures', 'NFO', 'FUT', None, None),
    ('index-options', 'NFO', 'CE', 100, 'CE'),
    ('commodities', 'MCX', 'FUT', None, None),
    ('currency', 'CDS', 'PE', 100, 'PE'),
])
def test_missing_explicit_expiry_never_uses_another_contract(monkeypatch, market, exchange, kind, strike, option_type):
    row = {'expiry': '2099-12-31', 'tradingsymbol': 'OTHER', 'instrument_token': '123', 'strike': 100}
    monkeypatch.setattr(market_feed, '_get_kite_instrument_index',
                        lambda *args: {'by_tsym': {}, 'by_name_type': {('TEST', kind): [row]}})
    def forbidden(*args):
        pytest.fail('Wrong-expiry contract reached broker quote request')
    adapter = SimpleNamespace(quote=forbidden, candles=forbidden)
    assert market_feed._kite_try_snapshot(adapter, exchange, 'TEST', '15m', market,
                                          expiry='2099-11-30', strike=strike, option_type=option_type) is None
