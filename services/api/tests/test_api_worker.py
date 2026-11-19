import json
from datetime import datetime,timedelta,timezone
from sqlalchemy import select
from app.db import TradingSession,Record,User
from app.worker import run_once
from app.config import Settings
from app.brokers import KiteAdapter
from app.auth import issue_token
import pytest

def config(**changes):
    t=datetime.now(timezone.utc)
    return {'name':'Explicit test','start_at':(t-timedelta(seconds=5)).isoformat(),'stop_entry_at':(t+timedelta(minutes=4)).isoformat(),'exit_at':(t+timedelta(minutes=5)).isoformat(),'target':'100','max_loss':'100','entry_rule':{'operator':'gte','threshold':'100'},**changes}
def start(c,**changes):
    r=c.post('/api/strategies',json=config(**changes)); assert r.status_code==201,r.text
    sid=r.json()['id']; r=c.post('/api/strategies/'+sid+'/sessions',headers={'idempotency-key':'unique-command-0001'})
    assert r.status_code==201,r.text
    return r.json()['id'],sid

def test_registration_one_time(client,database):
    with database.begin() as db: token=issue_token(db,'new@example.test','invite')
    body={'email':'new@example.test','password':'Long-password-123','token':token}
    assert client.post('/api/auth/register',json=body).status_code==201
    assert client.post('/api/auth/register',json=body).status_code==400

def test_tenant_isolation(logged,users):
    sid,strategy=start(logged)
    logged.post('/api/journal',json={'note':'private'})
    logged.post('/api/auth/logout')
    result=logged.post('/api/auth/login',json={'email':'two@example.test','password':'Correct-password-2'})
    logged.headers['x-csrf-token']=result.json()['csrf']
    assert logged.get('/api/sessions').json()==[]
    assert logged.get('/api/strategies').json()==[]
    assert logged.get('/api/records/journal').json()==[]
    assert logged.post('/api/sessions/'+sid+'/stop').status_code==404
    assert logged.post('/api/strategies/'+strategy+'/sessions',headers={'idempotency-key':'different-command'}).status_code==404
    assert logged.get('/api/members').status_code==403

def test_csrf_and_readonly(logged,database,users):
    assert logged.post('/api/journal',headers={'x-csrf-token':'bad'},json={'note':'x'}).status_code==403
    assert logged.post('/api/journal',headers={'origin':'https://evil.test'},json={'note':'x'}).status_code==403
    with database.begin() as db: db.get(User,users[0]).role='readonly'
    assert logged.post('/api/strategies',json=config()).status_code==403

def test_idempotency_and_stop_partial(logged,database):
    sid,strategy=start(logged)
    same=logged.post('/api/strategies/'+strategy+'/sessions',headers={'idempotency-key':'unique-command-0001'})
    assert same.json()['id']==sid
    run_once();run_once()
    data=logged.get('/api/sessions').json()[0]['data'];assert data['quantity']==5
    assert logged.post('/api/sessions/'+sid+'/stop').status_code==200
    run_once()
    session=logged.get('/api/sessions').json()[0]
    assert session['state']=='COMPLETED';assert session['data']['quantity']==0
    trades=logged.get('/api/records/trade').json()
    assert sum(t['quantity'] for t in trades if t['side']=='BUY')==sum(t['quantity'] for t in trades if t['side']=='SELL')==5
    run_once();assert len(logged.get('/api/records/trade').json())==2

@pytest.mark.parametrize('fault,expected',[('reject','ENTRY_PAUSED'),('margin','ENTRY_PAUSED'),('timeout','MANUAL_INTERVENTION_REQUIRED'),('disconnect','MANUAL_INTERVENTION_REQUIRED'),('stale','ENTRY_PAUSED'),('manual_conflict','MANUAL_INTERVENTION_REQUIRED')])
def test_faults(logged,fault,expected):
    start(logged,fault=fault);run_once();run_once();run_once()
    assert logged.get('/api/sessions').json()[0]['state']==expected
    assert not logged.get('/api/records/trade').json()

def test_restart_flattens_paper_exposure(logged):
    start(logged);run_once();run_once();run_once()
    assert logged.get('/api/sessions').json()[0]['data']['quantity']==10
    run_once(recover=True);run_once()
    s=logged.get('/api/sessions').json()[0]
    assert s['state']=='COMPLETED'; assert s['data']['quantity']==0
    assert s['data']['protective_action']=='WORKER_RECOVERY'

def test_target_gap(logged):
    start(logged,target='1');run_once();run_once();run_once()
    s=logged.get('/api/sessions').json()[0]
    assert s['state']=='COMPLETED';assert s['data']['protective_action']=='PROFIT_TARGET'

def test_missing_rule_and_live_input(logged):
    response=logged.post('/api/strategies',json=config(entry_rule=None));assert response.status_code==201
    assert logged.post('/api/strategies/'+response.json()['id']+'/sessions',headers={'idempotency-key':'missing-rule-test'}).status_code==422
    assert logged.post('/api/strategies',json=config(mode='live')).status_code==422
    assert logged.post('/api/strategies',json=config(target=1.2)).status_code==422

def test_live_gates():
    with pytest.raises(RuntimeError):Settings(live_trading_enabled=True,encryption_key='').assert_safe()
    adapter=object.__new__(KiteAdapter)
    for method in [adapter.place_order,adapter.modify_order,adapter.cancel_order]:
        with pytest.raises(PermissionError):method()

def test_session_revocation(logged):
    assert logged.post('/api/security/revoke-sessions').status_code==200
    assert logged.get('/api/me').status_code==401


def test_database_failure_rolls_back_simulated_fill(logged,database,monkeypatch):
    import app.worker as worker
    start(logged);run_once()
    original=worker.step
    def interrupted(db,session,clock):
        original(db,session,clock)
        raise RuntimeError('Injected database failure before commit')
    monkeypatch.setattr(worker,'step',interrupted)
    with pytest.raises(RuntimeError):run_once()
    assert logged.get('/api/records/trade').json()==[]
    assert logged.get('/api/sessions').json()[0]['data']['quantity']==0
    monkeypatch.setattr(worker,'step',original)
    run_once(recover=True)
    assert logged.get('/api/sessions').json()[0]['state']=='COMPLETED'

def test_expired_schedule_rejected(logged):
    old=datetime.now(timezone.utc)-timedelta(days=1)
    data=config(start_at=(old-timedelta(minutes=5)).isoformat(),stop_entry_at=(old-timedelta(minutes=1)).isoformat(),exit_at=old.isoformat())
    result=logged.post('/api/strategies',json=data)
    assert result.status_code==201
    assert logged.post('/api/strategies/'+result.json()['id']+'/sessions',headers={'idempotency-key':'expired-strategy-key'}).status_code==422

def test_login_lockout(client,users):
    for _ in range(5):assert client.post('/api/auth/login',json={'email':'one@example.test','password':'Wrong-password-000'}).status_code==401
    assert client.post('/api/auth/login',json={'email':'one@example.test','password':'Correct-password-1'}).status_code==429

def test_reused_key_other_strategy_conflicts(logged):
    start(logged)
    other=logged.post('/api/strategies',json=config(name='Another rule')).json()['id']
    assert logged.post('/api/strategies/'+other+'/sessions',headers={'idempotency-key':'unique-command-0001'}).status_code==409

def test_reset_token_one_time_revokes_sessions(logged,database):
    with database.begin() as db:token=issue_token(db,'one@example.test','reset')
    body={'token':token,'password':'New-password-12345'}
    assert logged.post('/api/auth/reset',json=body).status_code==200
    assert logged.get('/api/me').status_code==401
    assert logged.post('/api/auth/reset',json=body).status_code==400


def test_settings_normalization():
    assert Settings(database_url='postgres://user:pw@host:5432/db').database_url == 'postgresql+psycopg://user:pw@host:5432/db'
    assert Settings(database_url='postgresql://user:pw@host:5432/db').database_url == 'postgresql+psycopg://user:pw@host:5432/db'
    assert Settings(database_url='postgresql+psycopg://user:pw@host:5432/db').database_url == 'postgresql+psycopg://user:pw@host:5432/db'
    assert Settings(database_url='sqlite:///./hermes.db').database_url == 'sqlite:///./hermes.db'
    assert Settings(public_origin='https://matrix-market.up.railway.app///').public_origin == 'https://matrix-market.up.railway.app'
