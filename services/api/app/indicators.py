"""Version 1: Wilder ATR, SMA seed including first high-low; initial downtrend.
Final bands update from prior close. No warmup signal. Decimal throughout.
Reference: TradingView Supertrend help; initialization is explicitly versioned here.
"""
from decimal import Decimal

def supertrend(bars,period:int,multiplier:Decimal):
    if period<2 or multiplier<=0:raise ValueError('Invalid indicator parameters')
    values=[];trs=[];atr=None;upper=None;lower=None;direction=-1
    for i,bar in enumerate(bars):
        previous=bars[i-1].close if i else bar.close
        tr=max(bar.high-bar.low,abs(bar.high-previous),abs(bar.low-previous));trs.append(tr)
        if i+1<period:
            values.append({'value':None,'direction':None,'atr':None});continue
        atr=sum(trs,Decimal('0'))/period if atr is None else (atr*(period-1)+tr)/period
        mid=(bar.high+bar.low)/2;basic_upper=mid+multiplier*atr;basic_lower=mid-multiplier*atr
        next_upper=basic_upper if upper is None or basic_upper<upper or previous>upper else upper
        next_lower=basic_lower if lower is None or basic_lower>lower or previous<lower else lower
        if upper is not None:
            direction=(1 if bar.close>next_upper else -1) if direction==-1 else (-1 if bar.close<next_lower else 1)
        upper=next_upper;lower=next_lower
        values.append({'value':lower if direction==1 else upper,'direction':direction,'atr':atr})
    return values
