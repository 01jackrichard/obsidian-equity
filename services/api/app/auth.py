import hashlib, secrets, json
from datetime import datetime, timedelta, timezone
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from .db import get_db, User, LoginSession, Token, Record, MfaFactor, now
from .config import settings

hasher = PasswordHasher()
DUMMY_PASSWORD_HASH = hasher.hash(secrets.token_urlsafe(32))
def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def expiry(hours=12): return (datetime.now(timezone.utc)+timedelta(hours=hours)).isoformat()
def redact_sensitive(obj):
    if isinstance(obj, dict):
        return {
            k: ('[REDACTED]' if any(s in k.lower() for s in ('password', 'secret', 'token', 'key')) else redact_sensitive(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact_sensitive(v) for v in obj]
    return obj

def audit(db, user_id, event, details=None, session_id=''):
    sanitized = redact_sensitive(details or {})
    db.add(Record(user_id=user_id, session_id=session_id, kind='audit', payload=json.dumps({'event':event, 'details':sanitized})))
def issue_token(db, email, kind, role='member', hours=1):
    raw=secrets.token_urlsafe(32)
    db.add(Token(id=digest(raw), email=email.lower(), kind=kind, role=role, expires=expiry(hours)))
    return raw

def consume(db, raw, kind):
    item=db.scalar(select(Token).where(Token.id==digest(raw),Token.kind==kind).with_for_update())
    if not item or item.expires <= now(): raise HTTPException(400,'Invalid or expired token')
    db.delete(item)
    return item

def current_user(request: Request, db=Depends(get_db)):
    session=db.get(LoginSession,digest(request.cookies.get('hermes_session','')))
    if not session or session.expires <= now(): raise HTTPException(401,'Sign in required')
    user=db.get(User,session.user_id)
    if not user or user.disabled: raise HTTPException(401,'Account unavailable')
    if request.method not in {'GET','HEAD','OPTIONS'}:
        if request.headers.get('origin') != settings.public_origin or not secrets.compare_digest(request.headers.get('x-csrf-token',''),session.csrf):
            raise HTTPException(403,'CSRF check failed')
    if settings.require_mfa and not request.url.path.startswith('/api/security/mfa') and request.url.path not in {'/api/me','/api/auth/logout','/api/security/revoke-sessions'}:
        factor=db.get(MfaFactor,user.id)
        if not factor or not factor.enabled:raise HTTPException(403,'MFA enrollment required in Security settings')
    request.state.login_session=session
    return user

def writer(user=Depends(current_user)):
    if user.role=='readonly': raise HTTPException(403,'Read-only account')
    return user

def administrator(user=Depends(current_user)):
    if user.role not in {'owner','administrator'}: raise HTTPException(403,'Administrator required')
    return user

def verify(password, encoded):
    try: return hasher.verify(encoded,password)
    except (VerificationError,InvalidHashError): return False
