"""Fresh quotes must reach execution without historical API dependencies."""
from types import SimpleNamespace

import pytest

from app import market_feed


@pytest.mark.parametrize('websocket', [False, True])
def test_quote_path_never_downloads_history_or_public_fallback(monkeypatch, websocket):
    def forbidden(*args, **kwargs):
        pytest.fail('Historical/public API blocked the execution quote path')

    monkeypatch.setattr(market_feed, '_get_kite_instrument_index', lambda *args: {
        'by_tsym': {'TEST': {'tradingsymbol': 'TEST', 'instrument_token': '123', 'lot_size': 1}},
    })
    monkeypatch.setattr(market_feed, '_fetch_public_market_data', forbidden)
    feed = SimpleNamespace(subscribe=lambda *args: None, get_ltp=lambda *args, **kwargs: 101)
    monkeypatch.setattr(market_feed, 'get_websocket_feed', lambda: feed if websocket else None)
    adapter = SimpleNamespace(candles=forbidden, quote=(forbidden if websocket else
        lambda *args: {'NSE:TEST': {'last_price': 101}}))
    result = market_feed.get_live_market_snapshot('equity', 'TEST', kite_adapter=adapter,
                                                 require_broker_feed=True, include_history=False)
    assert result['feed_ok']
    assert result['price'] == 101
    assert result['bars'] == []
    assert result['source'].startswith('ZERODHA_KITE')
