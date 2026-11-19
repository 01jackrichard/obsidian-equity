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
