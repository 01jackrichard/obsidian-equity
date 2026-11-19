"""RFC 6238 TOTP (SHA-1, 30s, 6 digits), replay prevention and recovery codes."""
import base64,hashlib,hmac,json,secrets,struct,time
from urllib.parse import urlencode,quote
from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy import select,delete
from pydantic import Field
from .db import MfaFactor,LoginSession,get_db,now
from .config import settings
from .schemas import Strict
from .auth import current_user,verify,audit,expiry,digest
from .brokers import encrypt,decrypt
router=APIRouter(prefix='/api/security/mfa',tags=['MFA'])
class PasswordProof(Strict):password:str=Field(min_length=12,max_length=128)
class ConfirmProof(Strict):code:str=Field(min_length=6,max_length=64)
class DisableProof(PasswordProof):code:str=Field(min_length=6,max_length=64)

def totp(secret,counter):
    key=base64.b32decode(secret+'='*((8-len(secret)%8)%8))
    value=hmac.new(key,struct.pack('>Q',counter),hashlib.sha1).digest();offset=value[-1]&15
    binary=struct.unpack('>I',value[offset:offset+4])[0]&0x7fffffff
    return str(binary%1000000).zfill(6)
def accept_code(factor,code,at=None):
    if not code:return False
    hashes=json.loads(factor.recovery_hashes)
    hashed=digest(code.strip())
    if hashed in hashes:
        hashes.remove(hashed);factor.recovery_hashes=json.dumps(hashes);return True
    if len(code)!=6 or not code.isdigit():return False
    current=int((time.time() if at is None else at)//30)
    secret=decrypt(factor.encrypted_secret)
    for counter in (current-1,current,current+1):
        if counter>factor.last_counter and hmac.compare_digest(totp(secret,counter),code):factor.last_counter=counter;return True
    return False

def password_proof(user,password):
    if not verify(password,user.password):raise HTTPException(403,'Password confirmation failed')
@router.get('')
def status(user=Depends(current_user),db=Depends(get_db)):
    factor=db.get(MfaFactor,user.id)
    return {'enabled':bool(factor and factor.enabled),'required':settings.require_mfa,'available':bool(settings.encryption_key),'recovery_codes_remaining':len(json.loads(factor.recovery_hashes)) if factor and factor.enabled else 0}
@router.post('/begin')
def begin(body:PasswordProof,user=Depends(current_user),db=Depends(get_db)):
    password_proof(user,body.password)
    if not settings.encryption_key:raise HTTPException(409,'Encryption key must be configured before MFA enrollment')
    factor=db.scalar(select(MfaFactor).where(MfaFactor.user_id==user.id).with_for_update())
    if factor and factor.enabled:raise HTTPException(409,'MFA is already enabled')
    secret=base64.b32encode(secrets.token_bytes(20)).decode().rstrip('=')
    db.merge(MfaFactor(user_id=user.id,encrypted_secret=encrypt(secret),enabled=False,last_counter=-1,recovery_hashes='[]',enrollment_expires=expiry(1/6)))
    audit(db,user.id,'MFA_ENROLLMENT_STARTED');db.commit()
    uri='otpauth://totp/'+quote('Matrix Market:'+user.email)+'?'+urlencode({'secret':secret,'issuer':'Matrix Market','algorithm':'SHA1','digits':6,'period':30})
    return {'secret':secret,'uri':uri,'expires_in_seconds':600}
@router.post('/confirm')
def confirm(body:ConfirmProof,user=Depends(current_user),db=Depends(get_db)):
    factor=db.scalar(select(MfaFactor).where(MfaFactor.user_id==user.id).with_for_update())
    if not factor or factor.enabled or factor.enrollment_expires<=now():raise HTTPException(400,'Start a fresh MFA enrollment')
    if not accept_code(factor,body.code):raise HTTPException(400,'Invalid or already-used authenticator code')
    codes=[secrets.token_hex(10) for _ in range(10)]
    factor.enabled=True;factor.recovery_hashes=json.dumps([digest(c) for c in codes])
    db.execute(delete(LoginSession).where(LoginSession.user_id==user.id))
    audit(db,user.id,'MFA_ENABLED');db.commit()
    return {'recovery_codes':codes,'message':'MFA enabled. Save these recovery codes; sign in again with a fresh authenticator code or a recovery code.'}
@router.post('/disable')
def disable(body:DisableProof,user=Depends(current_user),db=Depends(get_db)):
    if settings.require_mfa:raise HTTPException(403,'MFA is required by deployment policy')
    password_proof(user,body.password)
    factor=db.scalar(select(MfaFactor).where(MfaFactor.user_id==user.id).with_for_update())
    if not factor or not factor.enabled or not accept_code(factor,body.code):raise HTTPException(403,'Invalid authenticator or recovery code')
    db.delete(factor);db.execute(delete(LoginSession).where(LoginSession.user_id==user.id));audit(db,user.id,'MFA_DISABLED');db.commit()
    return {'message':'MFA disabled; all sessions revoked'}
