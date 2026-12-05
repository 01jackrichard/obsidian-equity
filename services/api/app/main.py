import json, secrets, time
from decimal import Decimal
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select, delete, text
from sqlalchemy.exc import IntegrityError
from .db import *
from .auth import *
from .schemas import *
from .brokers import KiteAdapter, BrokerError, encrypt, decrypt
from .market_feed import get_kite_app_config, get_active_kite_adapter, router as market_router

@asynccontextmanager
async def lifespan(app):
    settings.assert_safe()
    yield
app=FastAPI(title='Obsidian Equity', version='0.1.0', lifespan=lifespan)
from fastapi.exceptions import RequestValidationError
from .security import BodyLimitMiddleware, validation_error, SECURITY_HEADERS
app.add_middleware(BodyLimitMiddleware)
app.add_exception_handler(RequestValidationError, validation_error)
limits=OrderedDict()
_redis_client = None
_redis_checked = False


def _get_redis_client():
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    _redis_checked = True
    if not settings.redis_url:
        return None
    try:
        import redis
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True)
        client.ping()
        _redis_client = client
    except Exception:
        _redis_client = None
    return _redis_client


def _check_rate_limit(key: str, limit: int = 20, window: int = 60) -> tuple[bool, int]:
    """Check rate limit using Redis when available, falling back to bounded in-memory OrderedDict."""
    r = _get_redis_client()
    if r is not None:
        try:
            rkey = f'hermes:rl:{key}'
            count = r.incr(rkey)
            if count == 1:
                r.expire(rkey, window)
            if count > limit:
                return False, 429
            return True, 200
        except Exception:
            pass

    clock = time.monotonic()
    if key not in limits:
        if len(limits) >= 10000:
            oldest = next(iter(limits))
            if limits[oldest] and limits[oldest][-1] >= clock - window:
                return False, 429
            limits.popitem(last=False)
        limits[key] = deque()
    limits.move_to_end(key)
    bucket = limits[key]
    while bucket and bucket[0] < clock - window:
        bucket.popleft()
    if len(bucket) >= limit:
        return False, 429
    bucket.append(clock)
    return True, 200


@app.middleware('http')
async def security(request, call_next):
    if request.url.path.startswith(('/api/auth/','/api/security/mfa','/api/agent/register')):
        key=request.client.host if request.client else 'unknown'
        allowed, _status = _check_rate_limit(key, limit=20, window=60)
        if not allowed:
            return Response('Rate limit exceeded',429,headers={**SECURITY_HEADERS,'Retry-After':'60'})
        if request.method=='POST' and request.url.path.startswith(('/api/auth/','/api/security/mfa')) and request.headers.get('origin')!=settings.public_origin:
            return Response('Origin rejected',403,headers=SECURITY_HEADERS)
    result=await call_next(request)
    result.headers['X-Content-Type-Options']='nosniff'
    result.headers['Cache-Control']='no-store'
    result.headers['Referrer-Policy']='strict-origin-when-cross-origin'
    result.headers['X-Frame-Options']='DENY'
    result.headers['X-XSS-Protection']='1; mode=block'
    result.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
    if settings.public_origin.startswith('https://'):
        result.headers['Strict-Transport-Security']='max-age=31536000; includeSubDomains; preload'
    return result

@app.get('/api/health')
def health(db=Depends(get_db)):
    db.execute(text('SELECT 1'))
    beat=db.get(Heartbeat,'paper-worker')
    try:
        healthy=bool(beat and 0 <= (datetime.now(timezone.utc)-datetime.fromisoformat(beat.updated)).total_seconds()<15)
    except (ValueError, TypeError):
        healthy=False
    return {
        'database': 'ok',
        'worker': 'healthy' if healthy else 'unavailable',
        'worker_role': 'paper',
        'live_execution': 'requires_account_and_agent_verification',
        'execution_journal_ready': bool(settings.execution_journal_ready),
        'mode': 'hybrid',
        'live_enabled': bool(settings.live_trading_enabled),
        'live_fo_enabled': bool(settings.live_fo_enabled),
        'external_user_live_trading_enabled': bool(settings.external_user_live_trading_enabled),
    }
@app.post('/api/auth/register',status_code=201)
def register(body: Registration,db=Depends(get_db)):
    invitation=consume(db,body.token,'invite')
    if invitation.email!=body.email.lower(): raise HTTPException(400,'Invitation email mismatch')
    user=User(email=body.email.lower(),password=hasher.hash(body.password),role=invitation.role,verified=True)
    db.add(user)
    try: db.flush()
    except IntegrityError: raise HTTPException(409,'Account already exists')
    audit(db,user.id,'ACCOUNT_REGISTERED')
    db.commit()
    return {'message':'Account created. Invitation verifies email possession; sign in.'}
@app.post('/api/auth/login')
def login(body: Credentials,response: Response,db=Depends(get_db)):
    user=db.scalar(select(User).where(User.email==body.email.lower()).with_for_update())
    if user and user.locked_until>now(): raise HTTPException(429,'Account temporarily locked')
    password_valid=verify(body.password,user.password if user else DUMMY_PASSWORD_HASH)
    if not user or not password_valid or user.disabled:
        if user:
            user.failures+=1
            if user.failures>=5: user.locked_until=expiry(.25)
            audit(db,user.id,'LOGIN_FAILED'); db.commit()
        raise HTTPException(401,'Invalid credentials')
    if not user.verified: raise HTTPException(403,'Verify your email')
    from .mfa import accept_code
    factor=db.scalar(select(MfaFactor).where(MfaFactor.user_id==user.id).with_for_update())
    if factor and factor.enabled and not accept_code(factor,body.otp):
        user.failures+=1
        if user.failures>=5:user.locked_until=expiry(.25)
        audit(db,user.id,'MFA_LOGIN_FAILED');db.commit()
        raise HTTPException(401,'Authenticator or recovery code required; code may be invalid or already used')
    user.failures=0; user.locked_until=''
    raw=secrets.token_urlsafe(32); csrf=secrets.token_urlsafe(32)
    db.add(LoginSession(id=digest(raw),user_id=user.id,csrf=csrf,expires=expiry()))
    audit(db,user.id,'LOGIN_SUCCEEDED'); db.commit()
    response.set_cookie('hermes_session',raw,httponly=True,secure=settings.secure_cookies,samesite='lax',max_age=43200,path='/')
    return {'csrf':csrf,'email':user.email,'role':user.role}
@app.get('/api/me')
def me(request: Request,user=Depends(current_user)):
    return {'id':user.id,'email':user.email,'role':user.role,'csrf':request.state.login_session.csrf,'mode':'paper'}
@app.post('/api/auth/logout')
def logout(request: Request,response: Response,user=Depends(current_user),db=Depends(get_db)):
    db.delete(request.state.login_session); db.commit(); response.delete_cookie('hermes_session',path='/')
    return {'message':'Signed out'}
@app.post('/api/security/revoke-sessions')
def revoke(user=Depends(current_user),db=Depends(get_db)):
    db.execute(delete(LoginSession).where(LoginSession.user_id==user.id)); audit(db,user.id,'SESSIONS_REVOKED'); db.commit()
    return {'message':'All sessions revoked'}
@app.post('/api/auth/reset-request')
def reset_request(body: EmailRequest,db=Depends(get_db)):
    user=db.scalar(select(User).where(User.email==body.email.lower()))
    if user and settings.smtp_host and settings.encryption_key:
        raw=issue_token(db,user.email,'reset')
        db.add(Record(user_id=user.id,kind='email',payload=encrypt(json.dumps({'to':user.email,'subject':'Reset your Matrix Market password','body':settings.public_origin+'/reset-password?token='+raw,'attempts':0}))))
        db.commit()
    return {'message':'If eligible, a reset link will be sent. Email delivery must be configured.'}
@app.post('/api/auth/reset')
def reset(body: Reset,db=Depends(get_db)):
    token=consume(db,body.token,'reset'); user=db.scalar(select(User).where(User.email==token.email))
    if not user: raise HTTPException(400,'Account unavailable')
    user.password=hasher.hash(body.password); user.failures=0; user.locked_until=''
    db.execute(delete(LoginSession).where(LoginSession.user_id==user.id)); audit(db,user.id,'PASSWORD_RESET'); db.commit()
    return {'message':'Password updated; all sessions revoked'}
@app.post('/api/invitations',status_code=201)
def invite(body: Invitation,user=Depends(administrator),db=Depends(get_db)):
    if body.role=='administrator' and user.role!='owner': raise HTTPException(403,'Owner required')
    raw=issue_token(db,body.email,'invite',body.role,48)
    audit(db,user.id,'INVITATION_CREATED',{'email':body.email,'role':body.role}); db.commit()
    return {'registration_url':settings.public_origin+'/register?token='+raw,'expires_in_hours':48}
@app.get('/api/members')
def members(user=Depends(administrator),db=Depends(get_db)):
    return [{'id':u.id,'email':u.email,'role':u.role,'disabled':u.disabled} for u in db.scalars(select(User))]
@app.post('/api/members/{member_id}/disable')
def disable(member_id: str,user=Depends(administrator),db=Depends(get_db)):
    member=db.get(User,member_id)
    if not member: raise HTTPException(404,'Member not found')
    if member.role in {'owner','administrator'} or member.id==user.id: raise HTTPException(403,'Cannot disable this account')
    member.disabled=True; db.execute(delete(LoginSession).where(LoginSession.user_id==member.id))
    audit(db,user.id,'MEMBER_DISABLED',{'member_id':member_id}); db.commit(); return {'disabled':True}
@app.get('/api/strategies')
def strategies(user=Depends(current_user),db=Depends(get_db)):
    def safe_json(p):
        try: return json.loads(p)
        except Exception: return {}
    return [{'id':s.id,'name':s.name,'version':s.version,'created':s.created,'config':safe_json(s.config)} for s in db.scalars(select(Strategy).where(Strategy.user_id==user.id).order_by(Strategy.created.desc()))]
@app.post('/api/strategies',status_code=201)
def create_strategy(body: StrategyInput,user=Depends(writer),db=Depends(get_db)):
    s=Strategy(user_id=user.id,name=body.name,config=body.model_dump_json()); db.add(s); db.flush()
    audit(db,user.id,'STRATEGY_VERSION_SAVED',{'strategy_id':s.id}); db.commit(); return {'id':s.id,'message':'Strategy saved successfully.'}
@app.post('/api/strategies/{strategy_id}/sessions',status_code=201)
def create_session(strategy_id: str,request: Request,user=Depends(writer),db=Depends(get_db)):
    strategy=db.scalar(select(Strategy).where(Strategy.id==strategy_id,Strategy.user_id==user.id))
    if not strategy: raise HTTPException(404,'Strategy not found')
    config=StrategyInput.model_validate_json(strategy.config)
    if (config.market=='synthetic' or config.condition_type in {'PRICE_GTE','PRICE_LTE'}) and not config.entry_rule:
        raise HTTPException(422,'Explicit entry rule required')
    if config.exit_at<=datetime.now(timezone.utc): raise HTTPException(422,'Schedule has expired')
    if config.mode=='live':
        from .live_policy import live_entry_denial
        denial = live_entry_denial(config, user)
        if denial: raise HTTPException(403, denial)
        adapter, connection = get_active_kite_adapter(db, user.id)
        if not adapter or not connection:
            raise HTTPException(409,'Connect your Zerodha Kite account before starting live real-money execution.')
    from .fundamental import get_fundamental_plan, get_daily_lockout, get_ist_now
    plan, plan_saved = get_fundamental_plan(db, user.id)
    if plan_saved and plan.active:
        now_ist = get_ist_now(datetime.now(timezone.utc))
        today_ist = now_ist.strftime('%Y-%m-%d')
        time_ist = now_ist.strftime('%H:%M')
        lockout = get_daily_lockout(db, user.id, today_ist)
        if lockout:
            raise HTTPException(422, f'Daily lockout active for today ({today_ist}): {lockout["reason"]}')
        if time_ist >= plan.close_time:
            raise HTTPException(422, f'Past daily square-off time ({plan.close_time} IST)')
        if time_ist < plan.open_time:
            raise HTTPException(422, f'Before daily opening time ({plan.open_time} IST)')
    key=request.headers.get('idempotency-key','')
    if not 16<=len(key)<=128: raise HTTPException(422,'Idempotency-Key of 16–128 characters required')
    old=db.scalar(select(Command).where(Command.user_id==user.id,Command.key==key))
    if old:
        prior=db.get(TradingSession,old.session_id)
        if not prior or prior.strategy_id!=strategy.id: raise HTTPException(409,'Idempotency key belongs to a different request')
        return {'id':old.session_id,'message':'Session already active for this request.'}
    session = TradingSession(
        user_id=user.id,
        strategy_id=strategy.id,
        snapshot=strategy.config,
        data=json.dumps({
            'explicitly_authorized': True,
            'authorized_at': now(),
            'authorized_by': user.id,
            'mode': config.mode,
        }),
    )
    db.add(session); db.flush()
    db.add(Command(user_id=user.id,session_id=session.id,kind='START',key=key)); audit(db,user.id,'START_REQUESTED',session_id=session.id)
    try: db.commit()
    except IntegrityError:
        db.rollback(); old=db.scalar(select(Command).where(Command.user_id==user.id,Command.key==key))
        return {'id':old.session_id,'message':'Session already active for this request.'}
    if config.mode == 'live':
        from .agent_api import _get_active_lease, _get_registered_devices
        lease = _get_active_lease(db, user_id=user.id)
        agent_ready = bool(lease.get('active_device_id'))
        warning = None
        if not agent_ready:
            devices = _get_registered_devices(db, user.id)
            conn_only = [d.get('device_name') or did for did, d in devices.items()
                         if (d.get('metrics') or {}).get('connection_only')]
            if conn_only:
                warning = (
                    f"Device {', '.join(conn_only)} is in connection-only mode and cannot execute trades. "
                    "Stop the connection monitor and start the trading agent (--run)."
                )
            else:
                warning = (
                    "No active Local Execution Agent holds an execution lease. "
                    "Live session is queued and will arm once your paired agent is running and ACTIVE."
                )
        msg = 'Live session armed and queued for Local Execution Agent.' if agent_ready else 'Live session queued; waiting for Local Execution Agent lease.'
        return {'id': session.id, 'message': msg, 'agent_ready': agent_ready, 'warning': warning}
    return {'id': session.id, 'message': 'Paper session requested. Worker is validating exposure.', 'agent_ready': True, 'warning': None}
@app.get('/api/sessions')
def sessions(user=Depends(current_user),db=Depends(get_db)):
    def safe_json(p):
        try: return json.loads(p)
        except Exception: return {}
    return [{'id':s.id,'state':s.state,'config':safe_json(s.snapshot),'data':safe_json(s.data),'created':s.created} for s in db.scalars(select(TradingSession).where(TradingSession.user_id==user.id).order_by(TradingSession.created.desc()))]
@app.post('/api/sessions/{session_id}/stop')
def stop(session_id: str,user=Depends(writer),db=Depends(get_db)):
    s=db.scalar(select(TradingSession).where(TradingSession.id==session_id,TradingSession.user_id==user.id).with_for_update())
    if not s: raise HTTPException(404,'Session not found')
    data=json.loads(s.data) if s.data else {}
    data['emergency']=True
    data['entry_cancelled']=True
    qty = int(data.get('quantity', 0))
    entered = int(data.get('entered', 0))
    if s.state in {'DRAFT', 'VALIDATING', 'READY', 'SCHEDULED'}:
        s.state = 'STOPPED'
        data['closed_at'] = now()
        data['outcome'] = 'STOPPED'
    elif s.state in {'ACTIVE', 'ENTRY_PAUSED', 'EXITING', 'RECONCILING'} and qty == 0 and entered == 0:
        s.state = 'COMPLETED'
        data['closed_at'] = now()
        data['outcome'] = 'CANCELLED'
        data['protective_action'] = data.get('protective_action') or 'USER_DISMISSED'
    else:
        s.state = 'EXITING'
    s.data=json.dumps(data)
    audit(db,user.id,'STOP_SESSION_REQUESTED',{'session_id':s.id,'state':s.state},session_id=s.id)
    db.commit()
    msg = 'Session dismissed and archived.' if s.state in {'COMPLETED', 'STOPPED'} else 'Exit requested. Position squaring off at market.'
    return {'message': msg, 'state': s.state}
@app.post('/api/sessions/clear-paused')
def clear_paused_sessions(user=Depends(writer), db=Depends(get_db)):
    sessions = list(db.scalars(
        select(TradingSession)
        .where(TradingSession.user_id == user.id, TradingSession.state == 'ENTRY_PAUSED')
        .with_for_update()
    ))
    cleared = 0
    for s in sessions:
        d = json.loads(s.data) if s.data else {}
        if int(d.get('quantity', 0)) == 0:
            d['emergency'] = True
            d['entry_cancelled'] = True
            d['closed_at'] = now()
            d['outcome'] = 'CANCELLED'
            d['protective_action'] = d.get('protective_action') or 'USER_DISMISSED'
            s.data = json.dumps(d)
            s.state = 'COMPLETED'
            audit(db, user.id, 'SESSION_DISMISSED', {'session_id': s.id}, session_id=s.id)
            cleared += 1
    db.commit()
    return {'cleared': cleared, 'message': f'Cleared and archived {cleared} paused session(s).'}
@app.get('/api/records/{kind}')
def records(kind: str,user=Depends(current_user),db=Depends(get_db)):
    if kind not in {'audit','order','trade','notification','journal'}: raise HTTPException(404,'Unknown record type')
    def safe_payload(p):
        try: return json.loads(p)
        except Exception: return {'raw': p}
    return [{'id':r.id,'session_id':r.session_id,'created':r.created,**safe_payload(r.payload)} for r in db.scalars(select(Record).where(Record.user_id==user.id,Record.kind==kind).order_by(Record.created.desc()).limit(500))]
@app.post('/api/journal',status_code=201)
def journal(body: JournalInput,user=Depends(writer),db=Depends(get_db)):
    db.add(Record(user_id=user.id,kind='journal',payload=body.model_dump_json())); db.commit(); return {'saved':True}
@app.get('/api/broker')
def broker(user=Depends(current_user),db=Depends(get_db)):
    connection=db.get(BrokerConnection,user.id)
    cfg=get_kite_app_config(db,user.id)
    is_connected=bool(connection and connection.expires>now())
    masked_key=(cfg['api_key'][:4]+'••••'+cfg['api_key'][-2:]) if cfg.get('api_key') and len(cfg['api_key'])>=6 else ('Configured' if cfg.get('api_key') else None)
    return {
        'status':'reauthentication_required' if connection and connection.expires<=now() else 'connected' if connection else 'disconnected',
        'account':connection.account if connection else None,
        'expires':connection.expires if connection else None,
        'configured':bool(cfg),
        'config_source':cfg.get('source'),
        'expected_user':cfg.get('expected_user') or None,
        'api_key_masked':masked_key,
        'redirect_url':settings.public_origin+'/api/broker/callback',
        'encryption_ready':bool(settings.encryption_key),
        'execution':'enabled' if is_connected else 'paper_fallback',
        'compliance':'Owner authorized' if is_connected else 'Awaiting Kite session',
    }

@app.post('/api/broker/config')
def save_broker_config(body: KiteAppConfigInput,user=Depends(writer),db=Depends(get_db)):
    if user.role!='owner': raise HTTPException(403,'Only the workspace owner can configure broker credentials.')
    if not settings.encryption_key: raise HTTPException(409,'Server ENCRYPTION_KEY env var must be configured first.')
    payload={'api_key':body.api_key.strip(),'encrypted_api_secret':encrypt(body.api_secret.strip()),'expected_user':body.expected_user.strip().upper()}
    db.add(Record(user_id=user.id,kind='kite_app_config',payload=json.dumps(payload)))
    audit(db,user.id,'BROKER_CONFIG_SAVED',{'expected_user':payload['expected_user']})
    db.commit()
    return {'saved':True,'message':'Zerodha Kite app credentials saved and encrypted. Click Connect with Zerodha to sign in.'}

@app.post('/api/broker/connect')
def connect(user=Depends(writer),db=Depends(get_db)):
    cfg=get_kite_app_config(db,user.id)
    if not cfg or not settings.encryption_key:
        raise HTTPException(409,'Configure your Zerodha Kite API Key, API Secret, and Client ID first.')
    if settings.kite_owner_user_id and settings.kite_owner_user_id!=user.id:
        raise HTTPException(403,'Broker access is bound to the configured workspace owner.')
    raw=issue_token(db,user.email,'kite',hours=.1); db.commit()
    adapter=KiteAdapter(api_key=cfg['api_key'],api_secret=cfg['api_secret'])
    return {'url':adapter.login_url()+'&redirect_params=state%3D'+raw}

@app.get('/api/broker/callback')
def callback(request_token: str,state: str,user=Depends(current_user),db=Depends(get_db)):
    token=consume(db,state,'kite')
    if token.email!=user.email: raise HTTPException(403,'Broker flow mismatch')
    cfg=get_kite_app_config(db,user.id)
    if not cfg: raise HTTPException(409,'Broker app configuration missing')
    db.commit()  # consume once before network exchange
    try:
        adapter=KiteAdapter(api_key=cfg['api_key'],api_secret=cfg['api_secret'])
        result=adapter.exchange(request_token)
        adapter.client.set_access_token(result['access_token']); profile=adapter.profile()
        expected=cfg.get('expected_user') or ''
        if expected and str(profile['user_id']).upper()!=expected.upper():
            raise ValueError('Account identity mismatch')
        from zoneinfo import ZoneInfo
        local=datetime.now(ZoneInfo('Asia/Kolkata'))
        expires=(local+timedelta(days=1)).replace(hour=6,minute=0,second=0,microsecond=0).astimezone(timezone.utc).isoformat()
        db.merge(BrokerConnection(user_id=user.id,account=profile['user_id'],encrypted_token=encrypt(result['access_token']),expires=expires))
        audit(db,user.id,'BROKER_CONNECTED',{'account':profile['user_id']}); db.commit()
    except Exception:
        audit(db,user.id,'BROKER_AUTH_FAILED'); db.commit(); raise HTTPException(502,'Broker authentication failed; reconnect manually')
    return RedirectResponse(settings.public_origin+'/dashboard/broker',303)

@app.post('/api/broker/disconnect')
def disconnect(user=Depends(writer),db=Depends(get_db)):
    connection=db.get(BrokerConnection,user.id)
    cfg=get_kite_app_config(db,user.id)
    if connection:
        try:
            KiteAdapter(decrypt(connection.encrypted_token),api_key=cfg.get('api_key'),api_secret=cfg.get('api_secret')).client.invalidate_access_token()
        except Exception:
            raise HTTPException(502,'Broker revocation unconfirmed; revoke directly with Zerodha and retry')
        db.delete(connection)
    audit(db,user.id,'BROKER_DISCONNECTED'); db.commit(); return {'disconnected':True}

@app.get('/api/broker/{resource}')
def broker_resource(resource: str,user=Depends(current_user),db=Depends(get_db)):
    if resource not in {'profile','funds','positions','orders','trades','holdings'}: raise HTTPException(404,'Resource unavailable')
    adapter, connection=get_active_kite_adapter(db,user.id)
    if not adapter or not connection: raise HTTPException(409,'Reconnect broker')
    try: return getattr(adapter,resource)()
    except Exception: raise HTTPException(502,'Broker unavailable; no action was retried')

@app.post('/api/broker/order')
def place_direct_broker_order(body: DirectBrokerOrderInput, request: Request, user=Depends(writer), db=Depends(get_db)):
    if not settings.live_trading_enabled:
        raise HTTPException(403, 'Live trading is disabled on the server (LIVE_TRADING_ENABLED=false)')
    if user.role != 'owner' and not settings.external_user_live_trading_enabled:
        raise HTTPException(403, 'External user live trading disabled.')
    if body.exchange in {'NFO', 'BFO', 'MCX', 'CDS'} and not settings.live_fo_enabled:
        raise HTTPException(403, 'Derivatives / F&O live trading is disabled (LIVE_FO_ENABLED=false)')
    if not body.confirm_live:
        raise HTTPException(400, 'Live real-money order requires explicit confirmation (confirm_live=True)')
    if not settings.execution_journal_ready:
        raise HTTPException(403, 'Live entry cutover is incomplete (EXECUTION_JOURNAL_READY=false)')
    adapter, connection = get_active_kite_adapter(db, user.id)
    if not adapter or not connection:
        raise HTTPException(409, 'Active Zerodha Kite session expired or not connected. Re-authenticate with Zerodha Kite first.')
    
    clean_symbol = body.tradingsymbol.strip().upper()
    tag = f"OE{int(time.time()) % 10000000:07d}"
    
    order_params = {
        'live_confirmed': True,
        'variety': 'regular',
        'exchange': body.exchange,
        'tradingsymbol': clean_symbol,
        'transaction_type': body.transaction_type,
        'quantity': body.quantity,
        'product': body.product,
        'validity': 'DAY',
        'tag': tag,
    }
    
    is_option = body.exchange in {'NFO', 'BFO', 'MCX'} and clean_symbol.endswith(('CE', 'PE'))
    
    if body.order_type == 'LIMIT':
        if not body.price:
            raise HTTPException(400, 'LIMIT order requires a positive limit price')
        try:
            limit_price = Decimal(str(body.price))
        except Exception:
            raise HTTPException(400, 'Invalid limit price format') from None
        if limit_price <= 0:
            raise HTTPException(400, 'LIMIT order price must be greater than zero')
        order_params['order_type'] = 'LIMIT'
        order_params['price'] = str(limit_price)
    elif is_option:
        tick = Decimal('0.05')
        ltp_val = None
        try:
            q_res = adapter.ltp([f"{body.exchange}:{clean_symbol}"])
            if isinstance(q_res, dict) and f"{body.exchange}:{clean_symbol}" in q_res:
                ltp_val = Decimal(str(q_res[f"{body.exchange}:{clean_symbol}"].get('last_price', 0)))
        except Exception:
            pass
        if not ltp_val or ltp_val <= 0:
            if body.price:
                ltp_val = Decimal(str(body.price))
            else:
                raise HTTPException(400, f"Cannot determine market price for option {clean_symbol}. Please specify a limit price.")
        buffer = max(Decimal('2.0'), ltp_val * Decimal('0.05'))
        if body.transaction_type == 'BUY':
            limit_p = ((ltp_val + buffer) / tick).quantize(Decimal('1')) * tick
        else:
            limit_p = max(tick, ((ltp_val - buffer) / tick).quantize(Decimal('1')) * tick)
        order_params['order_type'] = 'LIMIT'
        order_params['price'] = str(limit_p)
    else:
        order_params['order_type'] = 'MARKET'
        order_params['market_protection'] = '-1'

    try:
        from .agent_api import _get_registered_devices, _get_active_lease
        registered_devices = {
            did: d for did, d in _get_registered_devices(db, user.id).items()
            if d.get('status') != 'REVOKED'
        }
        if registered_devices:
            lease = _get_active_lease(db, user_id=user.id)
            if not lease.get('active_device_id'):
                raise HTTPException(
                    409,
                    'No active Local Execution Agent is running. Start your Local Execution Agent on your whitelisted IP to place live Zerodha orders.',
                )
            import hashlib
            from uuid import uuid5, NAMESPACE_URL
            key = request.headers.get('idempotency-key', '')
            if not 16 <= len(key) <= 100:
                raise HTTPException(400, 'A stable Idempotency-Key of 16 to 100 characters is required')
            cmd_id = str(uuid5(NAMESPACE_URL, user.id + ':direct-order:' + key))
            account_key = getattr(connection, 'account', user.id)
            tag = hashlib.sha256((account_key + ':direct:' + cmd_id).encode()).hexdigest()[:20]
            order_params['tag'] = tag
            fingerprint = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
            cmd_key = f'direct-order:{key}'
            existing_cmd = db.scalar(select(Command).where(Command.user_id == user.id, Command.key == cmd_key))
            if existing_cmd is None:
                req_payload = {**order_params, 'created_at': now(), 'request_fingerprint': fingerprint}
                db.add(Command(user_id=user.id, session_id=cmd_id, kind='direct_order', key=cmd_key, done=False))
                db.add(Record(user_id=user.id, session_id=cmd_id, kind='direct_order_req', payload=json.dumps(req_payload)))
                try:
                    db.commit()
                except IntegrityError:
                    db.rollback()
            original = db.scalar(select(Record).where(Record.user_id == user.id,
                Record.session_id == cmd_id, Record.kind == 'direct_order_req'))
            if original is None or json.loads(original.payload).get('request_fingerprint') != fingerprint:
                raise HTTPException(409, 'Idempotency-Key conflicts with an existing order request')

            deadline = time.monotonic() + 12.0
            res_payload = None
            while time.monotonic() < deadline:
                db.expire_all()
                res_rec = db.scalar(
                    select(Record)
                    .where(Record.user_id == user.id, Record.session_id == cmd_id, Record.kind == 'direct_order_res')
                    .limit(1)
                )
                if res_rec:
                    res_payload = json.loads(res_rec.payload or '{}')
                    break
                time.sleep(0.05)

            if res_payload is None:
                raise HTTPException(504, f'Order outcome pending; retain the same Idempotency-Key. Execution reference: {cmd_id}')
            if not res_payload.get('ok'):
                if res_payload.get('state') == 'SUBMISSION_UNKNOWN':
                    raise HTTPException(409, f'Order outcome unresolved; do not place a replacement. Execution reference: {cmd_id}')
                raise BrokerError(res_payload.get('error') or 'Order rejected by Local Execution Agent')
            order_id = str(res_payload.get('order_id') or '')
        else:
            raise HTTPException(409, 'Pair and start the Local Execution Agent before submitting live orders')
        audit(db, user.id, 'BROKER_DIRECT_ORDER_PLACED', {
            'order_id': order_id,
            'exchange': body.exchange,
            'symbol': clean_symbol,
            'side': body.transaction_type,
            'quantity': body.quantity,
            'product': body.product,
            'order_type': order_params['order_type'],
            'price': order_params.get('price'),
            'tag': tag,
        })
        db.add(Record(user_id=user.id, kind='order', payload=json.dumps({
            'order_id': order_id,
            'tradingsymbol': clean_symbol,
            'exchange': body.exchange,
            'side': body.transaction_type,
            'quantity': body.quantity,
            'product': body.product,
            'status': 'SUBMITTED',
            'order_type': order_params['order_type'],
            'price': order_params.get('price'),
            'tag': tag,
            'mode': 'live',
        })))
        db.commit()
        return {
            'success': True,
            'order_id': order_id,
            'tag': tag,
            'message': f"Order successfully submitted to Zerodha: {body.transaction_type} {body.quantity} {clean_symbol} ({body.product})",
        }
    except HTTPException:
        raise
    except Exception as exc:
        audit(db, user.id, 'BROKER_DIRECT_ORDER_FAILED', {
            'symbol': clean_symbol,
            'side': body.transaction_type,
            'quantity': body.quantity,
            'error': str(exc),
        })
        db.commit()
        raise HTTPException(400, f"Broker order rejected: {str(exc)}")


@app.get('/api/executions')
def execution_journal(user=Depends(current_user)):
    from .order_intents import journal_sessions
    with journal_sessions() as db:
        intents = list(db.scalars(select(OrderIntent).where(OrderIntent.user_id == user.id)
            .order_by(OrderIntent.created.desc()).limit(200)))
        return [{'execution_id': row.id, 'signal_id': row.signal_id,
                 'session_id': row.session_id, 'state': row.state,
                 'broker_status': row.broker_status, 'broker_order_id': row.broker_order_id,
                 'filled_quantity': row.filled_quantity, 'average_price': row.average_price,
                 'created': row.created, 'updated': row.updated, 'error': row.error,
                 'order': {key: json.loads(row.request).get(key) for key in (
                     'exchange', 'tradingsymbol', 'transaction_type', 'quantity', 'product', 'order_type', 'tag')}
                 } for row in intents]


@app.get('/api/executions/{execution_id}/events')
def execution_events(execution_id: str, user=Depends(current_user)):
    from .order_intents import journal_sessions
    with journal_sessions() as db:
        intent = db.get(OrderIntent, execution_id)
        if intent is None or intent.user_id != user.id:
            raise HTTPException(404, 'Execution not found')
        return [{'state': row.state, 'created': row.created, 'detail': json.loads(row.detail)}
                for row in db.scalars(select(OrderIntentEvent).where(OrderIntentEvent.intent_id == execution_id)
                    .order_by(OrderIntentEvent.created))]

app.include_router(market_router)

from .research import router as research_router
app.include_router(research_router)

from .mfa import router as mfa_router
app.include_router(mfa_router)

from .fundamental import router as fundamental_router
app.include_router(fundamental_router)

from .scanners import router as scanners_router
app.include_router(scanners_router)

from .agent_api import router as agent_router
app.include_router(agent_router)

@app.post('/api/sessions/kill-switch')
@app.post('/api/positions/square-off-all')
def emergency_kill_switch_all(user=Depends(writer), db=Depends(get_db)):
    """Instant Panic Kill-Switch:
    Immediately halts all active, scheduled, and validating sessions.
    Closes zero-quantity sessions immediately, transitions open-quantity sessions to EXITING,
    and routes broker-level order cancellation + position square-off to the active Local Execution Agent."""
    from .worker import TERMINAL
    from .agent_api import _get_registered_devices, _get_active_lease

    sessions = list(db.scalars(
        select(TradingSession)
        .where(TradingSession.user_id == user.id, TradingSession.state.not_in(TERMINAL))
        .with_for_update()
    ))
    halted = 0
    exiting = 0
    for session in sessions:
        data = json.loads(session.data) if session.data else {}
        data['emergency'] = True
        data['entry_cancelled'] = True
        data['protective_action'] = 'EMERGENCY_KILL_SWITCH'
        qty = int(data.get('quantity', 0) or 0)
        entered = int(data.get('entered', 0) or 0)
        if session.state in {'DRAFT', 'VALIDATING', 'READY', 'SCHEDULED'}:
            session.state = 'STOPPED'
            data['closed_at'] = now()
            data['outcome'] = 'STOPPED'
            halted += 1
        elif qty == 0 and entered == 0 and not data.get('active_entry_order') and not db.scalar(
            select(OrderIntent.id).where(OrderIntent.session_id == session.id,
                OrderIntent.state.in_(['SUBMISSION_PENDING', 'SUBMISSION_UNKNOWN', 'SUBMITTED']))
        ):
            session.state = 'COMPLETED'
            data['closed_at'] = now()
            data['outcome'] = 'CANCELLED'
            halted += 1
        else:
            session.state = 'EXITING'
            exiting += 1
        session.data = json.dumps(data)
        audit(db, user.id, 'EMERGENCY_KILL_SWITCH_TRIGGERED', {'session_id': session.id, 'state': session.state}, session.id)
    db.commit()

    broker_summary = ''
    broker_squared_off = 0
    broker_cancelled = 0
    registered_devices = {
        did: d for did, d in _get_registered_devices(db, user.id).items()
        if d.get('status') != 'REVOKED'
    }
    if registered_devices and settings.live_trading_enabled:
        lease = _get_active_lease(db, user_id=user.id)
        if lease.get('active_device_id'):
            cmd_id = uid()
            db.add(Command(user_id=user.id, session_id=cmd_id, kind='kill_switch_broker', key=f'kill-switch:{cmd_id}', done=False))
            db.add(Record(user_id=user.id, session_id=cmd_id, kind='kill_switch_req', payload=json.dumps({'created_at': now()})))
            db.commit()

            deadline = time.monotonic() + 10.0
            res_payload = None
            while time.monotonic() < deadline:
                db.expire_all()
                res_rec = db.scalar(
                    select(Record)
                    .where(Record.user_id == user.id, Record.session_id == cmd_id, Record.kind == 'kill_switch_res')
                    .limit(1)
                )
                if res_rec:
                    res_payload = json.loads(res_rec.payload or '{}')
                    break
                time.sleep(0.05)

            if res_payload and res_payload.get('ok'):
                broker_cancelled = int(res_payload.get('cancelled_orders', 0) or 0)
                broker_squared_off = len(res_payload.get('squared_off') or [])
                broker_summary = f' Broker: {broker_cancelled} order(s) cancelled, {broker_squared_off} position(s) squared off.'
                if res_payload.get('errors'):
                    broker_summary += f" Errors: {'; '.join(res_payload['errors'][:2])}"
            elif res_payload and not res_payload.get('ok'):
                broker_summary = f" Broker square-off error: {res_payload.get('error')}"
            else:
                broker_summary = ' Local Execution Agent did not confirm broker square-off within 10s.'
        else:
            broker_summary = ' No active Local Execution Agent running — start your laptop agent to square off live Zerodha positions.'

    return {
        'total': len(sessions),
        'halted': halted,
        'exiting': exiting,
        'requested': len(sessions) + broker_squared_off,
        'broker_cancelled': broker_cancelled,
        'broker_squared_off': broker_squared_off,
        'message': (
            f'Exit requested via emergency kill switch for {len(sessions)} session(s): '
            f'{halted} halted immediately, {exiting} actively exiting at market.{broker_summary}'
        ),
    }
