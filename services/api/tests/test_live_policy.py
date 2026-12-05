from types import SimpleNamespace
import pytest
from app.config import settings
from app.live_policy import live_entry_denial

@pytest.mark.parametrize('mode,enabled,external,fo,role,disabled,market,exchange,allowed', [
    ('paper',False,False,False,'member',False,'equity','NSE',True),
    ('live',False,True,True,'owner',False,'equity','NSE',False),
    ('live',True,False,False,'owner',False,'equity','NSE',True),
    ('live',True,False,True,'member',False,'equity','NSE',False),
    ('live',True,True,False,'member',False,'equity','NSE',True),
    ('live',True,True,True,'owner',True,'equity','NSE',False),
    ('live',True,True,False,'owner',False,'index-options','NFO',False),
    ('live',True,True,False,'owner',False,'equity','NFO',False),
    ('live',True,True,True,'owner',False,'commodities','MCX',True),
])
def test_live_permissions(monkeypatch,mode,enabled,external,fo,role,disabled,market,exchange,allowed):
    monkeypatch.setattr(settings,'execution_journal_ready',True)
    monkeypatch.setattr(settings,'live_trading_enabled',enabled)
    monkeypatch.setattr(settings,'external_user_live_trading_enabled',external)
    monkeypatch.setattr(settings,'live_fo_enabled',fo)
    cfg=SimpleNamespace(mode=mode,market=market,exchange=exchange)
    account=SimpleNamespace(role=role,disabled=disabled)
    assert (live_entry_denial(cfg,account) is None) == allowed
