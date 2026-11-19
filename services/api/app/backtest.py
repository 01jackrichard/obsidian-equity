"""Causal long-only replay: signal at close, execute at NEXT bar open."""
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
@dataclass(frozen=True)
class Bar:
    time: datetime
    open: Decimal
    close: Decimal

def replay(bars, threshold: Decimal, quantity: int, fees: Decimal, slippage: Decimal):
    if quantity<=0 or fees<0 or slippage<0 or threshold<=0: raise ValueError('Invalid replay parameters')
    previous=None; pending=False; entry=None; trades=[]; equity=[]
    for bar in bars:
        if previous and bar.time<=previous: raise ValueError('Bars must be strictly chronological')
        if min(bar.open,bar.close)<=0: raise ValueError('Invalid price')
        if pending and entry is None:
            entry=bar.open+slippage
            trades.append({'time':bar.time.isoformat(),'side':'BUY','price':str(entry),'quantity':quantity})
            pending=False
        if entry is None and bar.close>=threshold: pending=True
        value=(bar.close-entry)*quantity-fees if entry is not None else Decimal('0')
        equity.append(str(value)); previous=bar.time
    return {'mode':'backtest','trades':trades,'mark_to_market_equity':equity,'open_quantity':quantity if entry is not None else 0,'realized':None}
