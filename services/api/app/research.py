import hashlib,json
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy import select
from .auth import current_user,writer,audit
from .db import Record,get_db
from .research_models import Blueprint,ReplayRequest,CATALOG,TIMEFRAMES
from .replay import execute_replay
router=APIRouter(prefix='/api/research',tags=['Research'])
@router.get('/catalog')
def catalog(user=Depends(current_user)):
    return {'markets':CATALOG,'timeframes':TIMEFRAMES,'live_enabled':False}
def safe_loads(s, fallback=None):
    try: return json.loads(s)
    except Exception: return fallback if fallback is not None else {}

@router.get('/blueprints')
def blueprints(user=Depends(current_user),db=Depends(get_db)):
    return [{'id':r.id,'created':r.created,'config':safe_loads(r.payload)} for r in db.scalars(select(Record).where(Record.user_id==user.id,Record.kind=='blueprint').order_by(Record.created.desc()).limit(100))]
@router.post('/blueprints',status_code=201)
def save_blueprint(body:Blueprint,user=Depends(writer),db=Depends(get_db)):
    row=Record(user_id=user.id,kind='blueprint',payload=body.model_dump_json());db.add(row);db.flush()
    audit(db,user.id,'RESEARCH_BLUEPRINT_SAVED',{'id':row.id});db.commit()
    return {'id':row.id,'status':'research_only','message':'Saved immutable research configuration. No orders were submitted.'}
@router.post('/backtests',status_code=201)
def run_backtest(body:ReplayRequest,user=Depends(writer),db=Depends(get_db)):
    try:result=execute_replay(body)
    except ValueError as error:raise HTTPException(422,str(error))
    result['configuration']=body.blueprint.model_dump(mode='json')
    result['inputs']=body.model_dump(mode='json')
    result['data_sha256']=hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    row=Record(user_id=user.id,kind='backtest',payload=json.dumps(result));db.add(row);db.flush()
    audit(db,user.id,'BACKTEST_COMPLETED',{'id':row.id,'source':body.source,'bars':len(body.bars)})
    db.commit();return {'id':row.id,**result}
@router.get('/backtests')
def list_backtests(user=Depends(current_user),db=Depends(get_db)):
    return [{'id':r.id,'created':r.created,**{k:v for k,v in safe_loads(r.payload).items() if k in {'metrics','source','contract_symbol','configuration'}}} for r in db.scalars(select(Record).where(Record.user_id==user.id,Record.kind=='backtest').order_by(Record.created.desc()).limit(50))]
@router.get('/backtests/{record_id}')
def get_backtest(record_id:str,user=Depends(current_user),db=Depends(get_db)):
    row=db.scalar(select(Record).where(Record.id==record_id,Record.user_id==user.id,Record.kind=='backtest'))
    if not row:raise HTTPException(404,'Backtest not found')
    return {'id':row.id,'created':row.created,**json.loads(row.payload)}

@router.get('/sample')
def sample(timeframe:str='5m',user=Depends(current_user)):
    if timeframe not in TIMEFRAMES:raise HTTPException(422,'Unsupported timeframe')
    steps={'1m':60,'2m':120,'3m':180,'4m':240,'5m':300,'15m':900,'30m':1800,'1h':3600,'2h':7200,'3h':10800,'4h':14400,'1d':86400,'1w':604800}
    origin=datetime(2024,1,1,tzinfo=timezone.utc);bars=[];previous=Decimal('100')
    month_steps={'1mo':1,'3mo':3,'4mo':4,'6mo':6,'12mo':12}
    for i in range(160):
        if timeframe in month_steps:
            m_mult=month_steps[timeframe]
            months=i*m_mult
            timestamp=origin.replace(year=origin.year+months//12,month=months%12+1)
        else:timestamp=origin+timedelta(seconds=i*steps[timeframe])
        phase=i%40;close=Decimal('100')+Decimal(phase if phase<20 else 40-phase)*Decimal('0.75')
        bars.append({'time':timestamp.isoformat(),'open':str(previous),'high':str(max(previous,close)+Decimal('0.50')),'low':str(min(previous,close)-Decimal('0.50')),'close':str(close),'volume':100+i})
        previous=close
    return {'source':'synthetic','contract_symbol':'SYNTHETIC-RESEARCH','timeframe':timeframe,'lot_size':1,'tick_size':'0.05','bars':bars,'notice':'Fictional deterministic test candles. Not historical exchange prices or real lot metadata.'}
