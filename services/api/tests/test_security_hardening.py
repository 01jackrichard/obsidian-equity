import asyncio
from collections import deque
import time
import pytest
from pydantic import ValidationError
from app.config import Settings
from app.security import BodyLimitMiddleware
from app.main import limits


def test_validation_never_echoes_credentials(client):
    secret = 'Secret!'
    result = client.post('/api/auth/login', json={'email': 'member@example.test', 'password': secret, 'unexpected': 'PRIVATE-API-KEY'})
    assert result.status_code == 422
    assert secret not in result.text and 'PRIVATE-API-KEY' not in result.text
    assert all(set(error) == {'loc', 'type', 'msg'} for error in result.json()['detail'])
    assert result.headers['cache-control'] == 'no-store'


def test_oversized_declared_request_is_rejected(client):
    response = client.post('/api/auth/login', content=b'{}', headers={'content-length': str(8 * 1024 * 1024 + 1)})
    assert response.status_code == 413
    assert response.headers['x-content-type-options'] == 'nosniff'


def test_streamed_body_limit_without_content_length():
    async def run():
        calls, sent = [], []
        async def app(scope, receive, send): calls.append(True)
        messages = iter([{'type': 'http.request', 'body': b'123', 'more_body': True}, {'type': 'http.request', 'body': b'45', 'more_body': False}])
        async def receive(): return next(messages)
        async def send(message): sent.append(message)
        await BodyLimitMiddleware(app, max_bytes=4)({'type': 'http', 'method': 'POST', 'headers': []}, receive, send)
        assert not calls and sent[0]['status'] == 413
    asyncio.run(run())


def test_small_streamed_body_is_replayed_exactly():
    async def run():
        bodies = []
        async def app(scope, receive, send): bodies.append((await receive())['body'])
        messages = iter([{'type': 'http.request', 'body': b'12', 'more_body': True}, {'type': 'http.request', 'body': b'34', 'more_body': False}])
        async def receive(): return next(messages)
        async def send(message): pass
        await BodyLimitMiddleware(app, max_bytes=4)({'type': 'http', 'method': 'POST', 'headers': []}, receive, send)
        assert bodies == [b'1234']
    asyncio.run(run())


def test_early_security_rejection_is_not_cacheable(client):
    result = client.post('/api/auth/login', json={}, headers={'origin': 'https://untrusted.example'})
    assert result.status_code == 403
    assert result.headers['cache-control'] == 'no-store'
    assert result.headers['x-frame-options'] == 'DENY'


def test_rate_limiter_memory_is_bounded(client):
    limits.update((str(i), deque([time.monotonic()])) for i in range(10000))
    result = client.post('/api/auth/login', json={})
    assert result.status_code == 429
    assert len(limits) == 10000


def test_expired_rate_limit_slot_can_be_reused(client):
    limits.update((str(i), deque([time.monotonic() - 65])) for i in range(10000))
    result = client.post('/api/auth/login', json={})
    assert result.status_code == 422
    assert len(limits) == 10000


@pytest.mark.parametrize('origin', ['https://user:password@example.com', 'https://example.com/path', 'https://example.com?token=value', 'javascript:alert(1)', 'https://example.com#fragment'])
def test_invalid_public_origin_rejected(origin):
    with pytest.raises(ValidationError): Settings(_env_file=None, public_origin=origin)


def test_origin_trailing_slash_is_normalized():
    assert Settings(_env_file=None, public_origin='https://example.com/').public_origin == 'https://example.com'


def test_nonexistent_user_still_runs_password_verification(client, monkeypatch):
    import app.main as main
    calls = []
    monkeypatch.setattr(main, 'verify', lambda password, encoded: calls.append(encoded) or False)
    result = client.post('/api/auth/login', json={'email': 'missing@example.test', 'password': 'Never-a-valid-password'})
    assert result.status_code == 401
    assert calls == [main.DUMMY_PASSWORD_HASH]


@pytest.mark.parametrize('origin,secure', [('http://example.com', True), ('https://example.com', False)])
def test_remote_configuration_requires_https_and_secure_cookies(origin, secure):
    with pytest.raises(RuntimeError): Settings(_env_file=None, public_origin=origin, secure_cookies=secure).assert_safe()


def test_malformed_encryption_key_rejected():
    with pytest.raises(RuntimeError): Settings(_env_file=None, encryption_key='not-a-key').assert_safe()
