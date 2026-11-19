from datetime import datetime,timedelta,timezone,date
from decimal import Decimal as D
import pytest
try:
    from hypothesis import given, strategies as st
    HAS_HYPOTHESIS = True
except Exception:
    HAS_HYPOTHESIS = False
from app.domain import *
from app.backtest import Bar,replay
T=datetime(2026,1,5,5,tzinfo=timezone.utc)
@pytest.mark.parametrize('value,expected',[('100','PROFIT_TARGET'),('150','PROFIT_TARGET'),('-50','MAXIMUM_LOSS'),('-100','MAXIMUM_LOSS'),('99',None)])
def test_exact_and_gap_thresholds(value,expected):
    assert protective_action(D(value),D('100'),D('50'),T,T+timedelta(hours=1),T)==expected
@pytest.mark.parametrize('value',[1.2,float('nan'),'NaN','Infinity','-Infinity',True])
def test_invalid_money(value):
    with pytest.raises(ValueError): money(value)
def test_stale_and_emergency():
    assert protective_action(D('0'),D('100'),D('50'),T,T+timedelta(hours=1),T-timedelta(seconds=11))=='STALE_DATA'
    assert protective_action(D('0'),D('100'),D('50'),T,T,T)=='TIME_EXIT'
    assert protective_action(D('0'),D('100'),D('50'),T,T,T,True)=='EMERGENCY_STOP'
def test_transitions():
    with pytest.raises(ValueError): transition('DRAFT','ACTIVE')
    assert transition('DRAFT','VALIDATING')=='VALIDATING'
    with pytest.raises(ValueError): transition('COMPLETED','ACTIVE')
def test_partial_cancel_late_fill_dedup():
    order=Order('x',10,'BUY',state='OPEN'); order.fill('a',4,D('100.05'));order.fill('a',4,D('100.05'))
    assert order.filled==4
    order.cancel(); assert order.state=='CANCELLED'
    order.fill('late',2,D('100.10')); assert order.filled==6
    with pytest.raises(ValueError): order.fill('bad',5,D('100'))
def test_ambiguous_not_cancelled():
    with pytest.raises(ValueError): Order('x',10,'BUY',state='AMBIGUOUS').cancel()
@pytest.mark.parametrize('quantity,price',[(0,'100'),(3,'100'),(10,'100.03'),(10001,'100')])
def test_instrument_rejection(quantity,price):
    inst=Instrument('fixture',5,D('.05'),T.date()+timedelta(days=1),T)
    with pytest.raises(ValueError):inst.validate(quantity,D(price),T)
def test_stale_expired_instruments():
    for inst in [Instrument('x',1,D('.05'),T.date()-timedelta(days=1),T),Instrument('x',1,D('.05'),T.date(),T-timedelta(days=2))]:
        with pytest.raises(ValueError):inst.validate(1,D('100'),T)
@pytest.mark.parametrize('kind,side,qty,price,available',[('CE','SELL',1,'100','1000'),('FUT','BUY',1,'100','1000'),('CE','BUY',11,'100','1000'),('CE','BUY',10,'100','10')])
def test_risk(kind,side,qty,price,available):
    with pytest.raises(ValueError):risk_check(kind,side,qty,D(price),10,D('1000'),D(available))

if HAS_HYPOTHESIS:
    @given(st.integers(1,10000),st.integers(1,10000),st.integers(1,1000))
    def test_pnl_symmetry(entry,exit,qty):
        assert pnl('BUY',qty,D(entry)/100,D(exit)/100)['gross']==-pnl('SELL',qty,D(entry)/100,D(exit)/100)['gross']
else:
    @pytest.mark.parametrize('entry,exit,qty', [(1000, 1050, 50), (2000, 1900, 25), (50000, 50000, 100), (100, 200, 10)])
    def test_pnl_symmetry(entry,exit,qty):
        assert pnl('BUY',qty,D(entry)/100,D(exit)/100)['gross']==-pnl('SELL',qty,D(entry)/100,D(exit)/100)['gross']
def test_reconciliation_uncertainty():
    assert reconcile(0,0,False,False)=='COMPLETED'
    assert reconcile(5,5,False,False)=='EXITING'
    for args in [(0,1,False,False),(0,0,True,False),(0,0,False,True)]: assert reconcile(*args)=='MANUAL_INTERVENTION_REQUIRED'
def test_backtest_next_open():
    bars=[Bar(T,D('100'),D('110')),Bar(T+timedelta(minutes=1),D('120'),D('125'))]
    result=replay(bars,D('105'),2,D('1'),D('.05'))
    assert result['trades'][0]['price']=='120.05'
    assert result['trades'][0]['time']==bars[1].time.isoformat()
    assert replay(bars[:1],D('105'),2,D('1'),D('.05'))['trades']==[]
