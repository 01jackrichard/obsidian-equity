"""Validated metadata import and broker reconciliation primitives.
Not connected to live execution. Exchange freeze data must be independently supplied.
"""
import csv,io,hashlib,hmac
from dataclasses import dataclass
from datetime import datetime,date
from decimal import Decimal
from .domain import Instrument,money
@dataclass(frozen=True)
class Master:
    version: str
    received_at: datetime
    contracts: dict[str,Instrument]
    tokens: dict[str,str]

def import_master(raw: str,received_at: datetime,freeze_limits: dict[str,int]):
    rows=csv.DictReader(io.StringIO(raw));contracts={};tokens={}
    required={'instrument_token','tradingsymbol','exchange','segment','instrument_type','expiry','lot_size','tick_size'}
    if not required.issubset(set(rows.fieldnames or [])):raise ValueError('Missing instrument columns')
    for row in rows:
        if row['exchange']!='NFO' or row['instrument_type'] not in {'CE','PE','FUT'}:continue
        symbol=row['tradingsymbol']; token=row['instrument_token']
        if symbol in contracts or token in tokens.values():raise ValueError('Duplicate contract identity')
        if not token.isdigit() or not symbol or row['segment'] not in {'NFO-OPT','NFO-FUT'}:raise ValueError('Invalid contract identity')
        lot=int(row['lot_size']);tick=money(row['tick_size']);expiry=date.fromisoformat(row['expiry'])
        if lot<=0 or tick<=0:raise ValueError('Invalid contract metadata')
        # Unknown freeze limit makes a contract inactive for order validation.
        freeze=freeze_limits.get(symbol,0)
        contracts[symbol]=Instrument(symbol,lot,tick,expiry,received_at,row['instrument_type'],row['segment'],freeze,freeze>0 and expiry>=received_at.date())
        tokens[symbol]=token
    if not contracts:raise ValueError('No supported contracts')
    return Master(hashlib.sha256(raw.encode()).hexdigest(),received_at,contracts,tokens)

def postback_valid(order_id: str,timestamp: str,api_secret: str,checksum: str):
    expected=hashlib.sha256((order_id+timestamp+api_secret).encode()).hexdigest()
    return hmac.compare_digest(expected,checksum)

def match_ambiguous(intent:dict,orders:list[dict]):
    matches=[o for o in orders if all(o.get(k)==intent.get(k) for k in ('tag','tradingsymbol','transaction_type','quantity')) and intent['from_time']<=o.get('order_timestamp','')<=intent['to_time']]
    # No match is NOT evidence that an order failed; never authorize retry.
    return {'status':'MATCHED','order':matches[0]} if len(matches)==1 else {'status':'MANUAL_INTERVENTION_REQUIRED','matches':len(matches)}

def exposure(kind:str,side:str,quantity:int,price:Decimal,underlying:Decimal):
    if quantity<=0 or min(price,underlying)<=0 or side not in {'BUY','SELL'}:raise ValueError('Invalid exposure')
    if kind in {'CE','PE'} and side=='BUY':
        return {'model':'LONG_OPTION','premium_at_risk':price*quantity,'theoretical_max_loss':price*quantity,'underlying_notional':underlying*quantity}
    if kind in {'CE','PE'} and side=='SELL':
        return {'model':'SHORT_OPTION','premium_received':price*quantity,'theoretical_max_loss':None,'underlying_notional':underlying*quantity,'approval_required':True}
    if kind=='FUT':return {'model':side+'_FUTURES','theoretical_max_loss':None,'underlying_notional':underlying*quantity,'approval_required':True}
    raise ValueError('Unsupported risk model')
