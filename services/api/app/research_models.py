from datetime import datetime
from decimal import Decimal
from typing import Literal
from pydantic import Field,field_validator,model_validator
from .schemas import Strict, Candle
from .domain import money

CATALOG={
 'equity':{'label':'Equity','exchange':'NSE','underlyings':['RELIANCE','TCS','HDFCBANK','ICICIBANK','INFY','TATAMOTORS','SBIN','BHARTIARTL','ITC','LT','CUSTOM'],'types':['equity']},
 'index-futures':{'label':'Index futures','exchange':'NFO','underlyings':['NIFTY','BANKNIFTY','SENSEX'],'types':['future']},
 'index-options':{'label':'Index options','exchange':'NFO','underlyings':['NIFTY','BANKNIFTY'],'types':['call','put']},
 'commodities':{'label':'Commodities','exchange':'MCX','underlyings':['CRUDEOILM','NATURALGASM','GOLDM','SILVERM','CRUDEOIL','NATURALGAS','GOLD','SILVER','COPPER'],'types':['future','call','put']},
 'currency':{'label':'Currency','exchange':'CDS','underlyings':['USDINR','EURINR','GBPINR','JPYINR'],'types':['future','call','put']}
}
TIMEFRAMES=['1m','2m','3m','4m','5m','15m','30m','1h','2h','3h','4h','1d','1w','1mo','3mo','4mo','6mo','12mo']

class Blueprint(Strict):
    name:str=Field(min_length=3,max_length=120)
    market:Literal['equity','index-futures','index-options','commodities','currency']
    underlying:str=Field(min_length=1,max_length=40,pattern=r'^[A-Z0-9&._-]+$')
    contract_type:Literal['equity','future','call','put']
    timeframe:Literal['1m','2m','3m','4m','5m','15m','30m','1h','2h','3h','4h','1d','1w','1mo','3mo','4mo','6mo','12mo']
    lots:int=Field(ge=1,le=20,strict=True)
    rule:Literal['supertrend','price_threshold']
    atr_period:int=Field(default=10,ge=2,le=100,strict=True)
    multiplier:Decimal=Field(default=Decimal('3'),gt=0,le=20,decimal_places=4)
    threshold:Decimal|None=Field(default=None,gt=0,max_digits=16,decimal_places=4)
    target:Decimal=Field(gt=0,max_digits=16,decimal_places=4)
    stop:Decimal=Field(gt=0,max_digits=16,decimal_places=4)
    units:Literal['points','rupees','percent']
    side:Literal['BUY','SELL']='BUY'
    direction:Literal['long_only','short_only']='long_only'
    entry:Literal['confirmed_bullish_flip_or_explicit_threshold','confirmed_flip_or_explicit_threshold']='confirmed_bullish_flip_or_explicit_threshold'
    exit:Literal['bearish_flip_or_risk_or_end','flip_or_risk_or_end']='bearish_flip_or_risk_or_end'
    version:Literal[1]=1
    notes:str=Field(default='',max_length=2000)
    @field_validator('multiplier','target','stop','threshold',mode='before')
    @classmethod
    def decimal_inputs(cls,v):return None if v is None else money(v)
    @model_validator(mode='after')
    def valid_market(self):
        category=CATALOG[self.market]
        if self.contract_type not in category['types']:raise ValueError('Contract type does not belong to this market')
        if self.market!='equity' and self.underlying not in category['underlyings']:raise ValueError('Unsupported underlying')
        if self.side=='SELL' and self.direction=='long_only':self.direction='short_only'
        elif self.direction=='short_only' and self.side=='BUY':self.side='SELL'
        if self.units=='percent' and self.side=='BUY' and self.stop>=100:raise ValueError('Long-position stop must be below 100 percent')
        if self.units=='percent' and self.side=='SELL' and self.target>=100:raise ValueError('Short-position target must be below 100 percent')
        return self

class ReplayRequest(Strict):
    blueprint:Blueprint
    source:Literal['synthetic','uploaded']
    contract_symbol:str=Field(min_length=1,max_length=80,pattern=r'^[A-Z0-9&._-]+$')
    data_underlying:str=Field(min_length=1,max_length=40)
    data_contract_type:Literal['equity','future','call','put']
    data_timeframe:str
    lot_size:int=Field(ge=1,le=100000,strict=True)
    tick_size:Decimal=Field(gt=0,decimal_places=6)
    capital:Decimal=Field(gt=0,le=1000000000,decimal_places=4)
    fee_per_order:Decimal=Field(ge=0,decimal_places=4)
    slippage:Decimal=Field(ge=0,decimal_places=6)
    bars:list[Candle]=Field(min_length=3,max_length=5000)
    _decimal=field_validator('tick_size','capital','fee_per_order','slippage',mode='before')(money)
    @model_validator(mode='after')
    def matching_data(self):
        bp=self.blueprint
        if self.data_underlying!=bp.underlying or self.data_contract_type!=bp.contract_type or self.data_timeframe!=bp.timeframe:raise ValueError('Dataset must match underlying, contract type and timeframe; no substitution allowed')
        if self.source=='synthetic' and not self.contract_symbol.startswith('SYNTHETIC-'):raise ValueError('Synthetic contracts must be explicitly labelled')
        if any(a.time>=b.time for a,b in zip(self.bars,self.bars[1:])):raise ValueError('Candles must be unique and strictly chronological')
        if self.slippage%self.tick_size:raise ValueError('Slippage must align to tick size')
        if any(any(p%self.tick_size for p in (b.open,b.high,b.low,b.close)) for b in self.bars):raise ValueError('Candle prices must align to declared tick size')
        return self
