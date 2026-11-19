from datetime import datetime,timedelta,timezone
from decimal import Decimal as D
import pytest
from pydantic import ValidationError
from app.research_models import Blueprint,Candle,ReplayRequest
from app.indicators import supertrend
from app.replay import execute_replay

T=datetime(2026,1,5,tzinfo=timezone.utc)
def blueprint(**changes):
    return {'name':'Test research','market':'commodities','underlying':'GOLD','contract_type':'future','timeframe':'5m','lots':1,'rule':'price_threshold','threshold':'100','target':'10','stop':'5','units':'points',**changes}
def candle(i,o,c=None,high=None,low=None):
    c=c or o
    return {'time':(T+timedelta(minutes=5*i)).isoformat(),'open':str(o),'close':str(c),'high':str(high or max(D(o),D(c))),'low':str(low or min(D(o),D(c))),'volume':10}
def request(bars=None,**changes):
    return ReplayRequest.model_validate({'blueprint':blueprint(),'source':'synthetic','contract_symbol':'SYNTHETIC-TEST','data_underlying':'GOLD','data_contract_type':'future','data_timeframe':'5m','lot_size':1,'tick_size':'0.05','capital':'10000','fee_per_order':'0','slippage':'0','bars':bars or [candle(0,'100'),candle(1,'101'),candle(2,'102')],**changes})

def test_signal_executes_next_open_not_same_close():
    result=execute_replay(request([candle(0,'99','100'),candle(1,'103'),candle(2,'104')]))
    assert D(result['trades'][0]['entry_price'])==D('103')
    assert result['trades'][0]['entry_at']==(T+timedelta(minutes=5)).isoformat()

def test_stop_wins_when_both_levels_touched():
    result=execute_replay(request([candle(0,'100'),candle(1,'100','100','115','90'),candle(2,'101')]))
    assert result['trades'][0]['reason']=='STOP'
    assert D(result['trades'][0]['exit_price'])==95

def test_stop_gap_fills_worse_than_limit():
    result=execute_replay(request([candle(0,'100'),candle(1,'100'),candle(2,'80')]))
    assert result['trades'][0]['reason']=='STOP_GAP'
    assert D(result['trades'][0]['exit_price'])==80

@pytest.mark.parametrize('units,target,stop,quantity',[('rupees','20','10',2),('percent','10','5',1),('points','10','5',1)])
def test_risk_units(units,target,stop,quantity):
    r=request([candle(0,'100'),candle(1,'100'),candle(2,'111')],blueprint=blueprint(units=units,target=target,stop=stop,lots=quantity))
    result=execute_replay(r)
    assert D(result['trades'][0]['exit_price'])==110
    assert D(result['metrics']['gross'])==D(10)*quantity

def test_fees_and_slippage_are_reconciled():
    result=execute_replay(request(fee_per_order='2',slippage='0.05'))
    trades=result['trades'];assert D(result['metrics']['net'])==sum(D(t['net']) for t in trades)
    assert D(result['metrics']['costs'])==4
    assert D(result['metrics']['final_equity'])==D('10000')+D(result['metrics']['net'])

def test_capital_rejection_is_visible():
    result=execute_replay(request(capital='50'))
    assert result['trades']==[] and result['events'][0]['event']=='INSUFFICIENT_SIMULATED_CAPITAL'

def test_no_threshold_means_no_replay():
    with pytest.raises(ValueError,match='threshold'):execute_replay(request(blueprint=blueprint(threshold=None)))

@pytest.mark.parametrize('change',[{'data_underlying':'NIFTY'},{'data_contract_type':'equity'},{'data_timeframe':'15m'},{'contract_symbol':'GOLDREAL'},{'lot_size':0},{'capital':100.1},{'tick_size':'NaN'},{'slippage':'0.03'}])
def test_bad_data_rejected(change):
    with pytest.raises(ValidationError):request(**change)

def test_ohlc_validation():
    with pytest.raises(ValidationError):Candle.model_validate(candle(0,'100','110','105','99'))
    with pytest.raises(ValidationError):request([candle(1,'100'),candle(0,'100'),candle(2,'100')])

@pytest.mark.parametrize('change',[{'underlying':'UNKNOWN'},{'contract_type':'equity'},{'lots':1.5},{'units':'percent','stop':'100'},{'atr_period':1}])
def test_blueprint_validation(change):
    with pytest.raises(ValidationError):Blueprint.model_validate(blueprint(**change))

def test_atr_seed_and_initialization():
    bars=[Candle.model_validate(candle(i,'100','100','101','99')) for i in range(5)]
    result=supertrend(bars,3,D('3'))
    assert result[0]['value'] is None and result[1]['value'] is None
    assert result[2]=={'value':D('106'),'direction':-1,'atr':D('2')}

def test_indicator_prefix_invariance():
    bars=[Candle.model_validate(candle(i,str(100+i),str(101+i))) for i in range(30)]
    all_values=supertrend(bars,5,D('2'))
    for length in range(6,30):assert supertrend(bars[:length],5,D('2'))==all_values[:length]

def test_supertrend_no_warmup_entry():
    r=request(blueprint=blueprint(rule='supertrend',atr_period=10))
    assert execute_replay(r)['trades']==[]

def test_saved_replay_tenant_isolation(logged):
    saved=logged.post('/api/research/blueprints',json=blueprint());assert saved.status_code==201
    payload=request().model_dump(mode='json')
    result=logged.post('/api/research/backtests',json=payload);assert result.status_code==201,result.text
    replay_id=result.json()['id']
    assert logged.get('/api/research/backtests/'+replay_id).json()['inputs']['bars']==payload['bars']
    logged.post('/api/auth/logout')
    session=logged.post('/api/auth/login',json={'email':'two@example.test','password':'Correct-password-2'})
    logged.headers['x-csrf-token']=session.json()['csrf']
    assert logged.get('/api/research/blueprints').json()==[]
    assert logged.get('/api/research/backtests').json()==[]
    assert logged.get('/api/research/backtests/'+replay_id).status_code==404

def test_demo_data_unmistakably_synthetic(logged):
    sample=logged.get('/api/research/sample?timeframe=5m').json()
    assert sample['source']=='synthetic' and sample['contract_symbol'].startswith('SYNTHETIC-')
    assert len(sample['bars'])==160
    assert logged.get('/api/research/sample?timeframe=1s').status_code==422

def test_sell_short_execution_target_and_stop():
    # SELL enters when close <= 100 (at bar 0 close 99), enters at bar 1 open (100), target 90, stop 105
    r_win = request([candle(0,'100','99'),candle(1,'100','95','102','88'),candle(2,'95')], blueprint=blueprint(side='SELL', threshold='100', target='10', stop='5'))
    res_win = execute_replay(r_win)
    assert res_win['trades'][0]['side'] == 'SELL'
    assert res_win['trades'][0]['reason'] == 'TARGET'
    assert D(res_win['trades'][0]['entry_price']) == D('100')
    assert D(res_win['trades'][0]['exit_price']) == D('90')
    assert D(res_win['metrics']['gross']) == D('10')

    # Both target (90) and stop (105) hit on bar 1 -> stop wins for short!
    r_both = request([candle(0,'100','99'),candle(1,'100','100','106','88'),candle(2,'100')], blueprint=blueprint(side='SELL', threshold='100', target='10', stop='5'))
    res_both = execute_replay(r_both)
    assert res_both['trades'][0]['reason'] == 'STOP'
    assert D(res_both['trades'][0]['exit_price']) == D('105')
    assert D(res_both['metrics']['gross']) == D('-5')

    # Short gap stop at open above stop price
    r_gap = request([candle(0,'100','99'),candle(1,'100'),candle(2,'112')], blueprint=blueprint(side='SELL', threshold='100', target='10', stop='5'))
    res_gap = execute_replay(r_gap)
    assert res_gap['trades'][0]['reason'] == 'STOP_GAP'
    assert D(res_gap['trades'][0]['exit_price']) == D('112')
