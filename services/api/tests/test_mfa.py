import json,time
from cryptography.fernet import Fernet
from sqlalchemy import select
from app.db import MfaFactor
from app.config import settings
from app.mfa import totp,accept_code
from app.brokers import encrypt
import pytest
SECRET='GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'

def test_rfc6238_vector_6_digits():
    assert totp(SECRET,1)=='287082'

def test_replay_rejected(monkeypatch):
    monkeypatch.setattr(settings,'encryption_key',Fernet.generate_key().decode())
    factor=MfaFactor(user_id='test',encrypted_secret=encrypt(SECRET),enabled=True,last_counter=-1,recovery_hashes='[]',enrollment_expires='')
    assert accept_code(factor,'287082',at=59)
    assert not accept_code(factor,'287082',at=59)

def test_enrollment_login_recovery(logged,database,monkeypatch):
    monkeypatch.setattr(settings,'encryption_key',Fernet.generate_key().decode())
    begin=logged.post('/api/security/mfa/begin',json={'password':'Correct-password-1'})
    assert begin.status_code==200
    secret=begin.json()['secret'];code=totp(secret,int(time.time()//30))
    result=logged.post('/api/security/mfa/confirm',json={'code':code});assert result.status_code==200,result.text
    codes=result.json()['recovery_codes'];assert len(codes)==10
    assert logged.get('/api/me').status_code==401
    with database() as db:
        factor=db.scalar(select(MfaFactor))
        assert secret not in factor.encrypted_secret
        assert codes[0] not in factor.recovery_hashes
    login={'email':'one@example.test','password':'Correct-password-1'}
    assert logged.post('/api/auth/login',json=login).status_code==401
    assert logged.post('/api/auth/login',json={**login,'otp':code}).status_code==401
    first=logged.post('/api/auth/login',json={**login,'otp':codes[0]});assert first.status_code==200
    assert logged.post('/api/auth/login',json={**login,'otp':codes[0]}).status_code==401

def test_policy_blocks_financial_routes_but_allows_setup(logged,monkeypatch):
    monkeypatch.setattr(settings,'require_mfa',True)
    assert logged.get('/api/me').status_code==200
    assert logged.get('/api/security/mfa').status_code==200
    assert logged.get('/api/strategies').status_code==403

def test_begin_requires_password(logged,monkeypatch):
    monkeypatch.setattr(settings,'encryption_key',Fernet.generate_key().decode())
    assert logged.post('/api/security/mfa/begin',json={'password':'Incorrect-password'}).status_code==403
