import os
os.environ['DATABASE_URL']='sqlite://'
os.environ['SECURE_COOKIES']='false'
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from app.db import Base, get_db, User, Token
from app.auth import hasher, issue_token
from app.main import app, limits
import app.worker as worker
@pytest.fixture
def database(monkeypatch):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory=sessionmaker(engine,expire_on_commit=False)
    def dependency():
        with factory() as db: yield db
    app.dependency_overrides[get_db]=dependency
    monkeypatch.setattr(worker,'SessionLocal',factory)
    limits.clear()
    yield factory
    app.dependency_overrides.clear(); engine.dispose()
@pytest.fixture
def client(database):
    with TestClient(app,headers={'origin':'http://localhost:3000'}) as c: yield c
@pytest.fixture
def users(database):
    with database.begin() as db:
        a=User(email='one@example.test',password=hasher.hash('Correct-password-1'),verified=True,role='owner')
        b=User(email='two@example.test',password=hasher.hash('Correct-password-2'),verified=True)
        db.add_all([a,b]); db.flush(); return a.id,b.id
@pytest.fixture
def logged(client,users):
    result=client.post('/api/auth/login',json={'email':'one@example.test','password':'Correct-password-1'})
    assert result.status_code==200
    client.headers['x-csrf-token']=result.json()['csrf']
    return client
