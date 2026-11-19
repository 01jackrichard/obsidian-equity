import json
from cryptography.fernet import Fernet
from sqlalchemy import select
from app.db import Record
from app.config import settings
from app.brokers import encrypt,decrypt
import app.email_worker as worker

def test_encrypted_delivery_with_mock_smtp(database,monkeypatch):
    monkeypatch.setattr(settings,'encryption_key',Fernet.generate_key().decode())
    monkeypatch.setattr(settings,'smtp_host','smtp.example.test')
    monkeypatch.setattr(settings,'smtp_from','hermes@example.test')
    monkeypatch.setattr(worker,'SessionLocal',database)
    sent=[]
    class SMTP:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def starttls(self,**kwargs):pass
        def send_message(self,message):sent.append(message)
    monkeypatch.setattr(worker.smtplib,'SMTP',SMTP)
    with database.begin() as db:
        encrypted=encrypt(json.dumps({'to':'test@example.test','subject':'Test','body':'test-reset-token','attempts':0}))
        assert 'test-reset-token' not in encrypted
        db.add(Record(user_id='test-user',kind='email',payload=encrypted))
    worker.deliver_once()
    assert len(sent)==1
    with database() as db:
        job=db.scalar(select(Record))
        assert job.kind=='email_sent' and 'test-reset-token' not in job.payload
