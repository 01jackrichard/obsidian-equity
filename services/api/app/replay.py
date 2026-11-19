"""Conservative causal OHLC replay. Signals at close, fills at next open.
Supports directional BUY (long) or SELL (short); at most one open position.
If both risk levels touch in the same bar, stop wins.
All-in notional reservation is intentionally conservative for futures.
"""
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from .indicators import supertrend
from .research_models import ReplayRequest

ZERO = Decimal('0')


def quantize(price, tick, buy):
    return (price / tick).to_integral_value(rounding=ROUND_CEILING if buy else ROUND_FLOOR) * tick


def execute_replay(request: ReplayRequest):
    cfg = request.blueprint
    bars = request.bars
    quantity = cfg.lots * request.lot_size
    is_short = (cfg.side == 'SELL' or cfg.direction == 'short_only')
    side_label = 'SELL' if is_short else 'BUY'

    if cfg.rule == 'price_threshold' and cfg.threshold is None:
        raise ValueError('Explicit threshold required')

    indicator = supertrend(bars, cfg.atr_period, cfg.multiplier) if cfg.rule == 'supertrend' else [None] * len(bars)
    realized = ZERO
    fees = ZERO
    position = None
    pending = None
    trades = []
    curve = []
    events = []
    peak = request.capital
    drawdown = ZERO

    def exit_position(price, bar, reason):
        nonlocal position, realized, fees
        if is_short:
            execution = quantize(price + request.slippage, request.tick_size, True)
            gross = (position['price'] - execution) * quantity
        else:
            execution = quantize(max(request.tick_size, price - request.slippage), request.tick_size, False)
            gross = (execution - position['price']) * quantity
        cost = request.fee_per_order * 2
        realized += gross
        fees += request.fee_per_order
        trades.append({
            'side': side_label,
            'entry_at': position['time'],
            'exit_at': bar.time.isoformat(),
            'entry_price': str(position['price']),
            'exit_price': str(execution),
            'quantity': quantity,
            'gross': str(gross),
            'costs': str(cost),
            'net': str(gross - cost),
            'reason': reason,
        })
        position = None

    for i, bar in enumerate(bars):
        exited = False
        if position:
            if is_short:
                if bar.open >= position['stop']:
                    exit_position(bar.open, bar, 'STOP_GAP')
                    exited = True
                elif bar.open <= position['target']:
                    exit_position(position['target'], bar, 'TARGET')
                    exited = True
                elif pending == 'exit':
                    exit_position(bar.open, bar, 'BULLISH_FLIP')
                    exited = True
            else:
                if bar.open <= position['stop']:
                    exit_position(bar.open, bar, 'STOP_GAP')
                    exited = True
                elif bar.open >= position['target']:
                    exit_position(position['target'], bar, 'TARGET')
                    exited = True
                elif pending == 'exit':
                    exit_position(bar.open, bar, 'BEARISH_FLIP')
                    exited = True
        elif pending == 'entry':
            entry = (
                quantize(max(request.tick_size, bar.open - request.slippage), request.tick_size, False)
                if is_short
                else quantize(bar.open + request.slippage, request.tick_size, True)
            )
            available = request.capital + realized - fees
            if entry * quantity + request.fee_per_order * 2 > available:
                events.append({'time': bar.time.isoformat(), 'event': 'INSUFFICIENT_SIMULATED_CAPITAL'})
            else:
                target_delta = (
                    cfg.target / quantity
                    if cfg.units == 'rupees'
                    else entry * cfg.target / 100
                    if cfg.units == 'percent'
                    else cfg.target
                )
                stop_delta = (
                    cfg.stop / quantity
                    if cfg.units == 'rupees'
                    else entry * cfg.stop / 100
                    if cfg.units == 'percent'
                    else cfg.stop
                )
                if is_short:
                    if entry - target_delta <= 0:
                        raise ValueError('Target level must remain positive for a short position')
                    position = {
                        'price': entry,
                        'time': bar.time.isoformat(),
                        'target': quantize(entry - target_delta, request.tick_size, False),
                        'stop': quantize(entry + stop_delta, request.tick_size, True),
                    }
                else:
                    if entry - stop_delta <= 0:
                        raise ValueError('Stop level must remain positive for a long position')
                    position = {
                        'price': entry,
                        'time': bar.time.isoformat(),
                        'target': quantize(entry + target_delta, request.tick_size, True),
                        'stop': quantize(entry - stop_delta, request.tick_size, False),
                    }
                fees += request.fee_per_order

        pending = None
        if position:
            if is_short:
                if bar.high >= position['stop']:
                    exit_position(position['stop'], bar, 'STOP')
                    exited = True
                elif bar.low <= position['target']:
                    exit_position(position['target'], bar, 'TARGET')
                    exited = True
            else:
                if bar.low <= position['stop']:
                    exit_position(position['stop'], bar, 'STOP')
                    exited = True
                elif bar.high >= position['target']:
                    exit_position(position['target'], bar, 'TARGET')
                    exited = True

        if i == len(bars) - 1 and position:
            exit_position(bar.close, bar, 'END_OF_DATA')
            exited = True

        if i < len(bars) - 1:
            if cfg.rule == 'supertrend':
                current = indicator[i]['direction']
                previous = indicator[i - 1]['direction'] if i else None
                if is_short:
                    if position and previous == -1 and current == 1:
                        pending = 'exit'
                    elif position is None and not exited and previous == 1 and current == -1:
                        pending = 'entry'
                else:
                    if position and previous == 1 and current == -1:
                        pending = 'exit'
                    elif position is None and not exited and previous == -1 and current == 1:
                        pending = 'entry'
            elif not position and not exited:
                if is_short and bar.close <= cfg.threshold:
                    pending = 'entry'
                elif not is_short and bar.close >= cfg.threshold:
                    pending = 'entry'

        if position:
            unrealized = (position['price'] - bar.close) * quantity if is_short else (bar.close - position['price']) * quantity
        else:
            unrealized = ZERO

        equity = request.capital + realized - fees + unrealized
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
        curve.append({
            'time': bar.time.isoformat(),
            'equity': str(equity),
            'net': str(equity - request.capital),
            'drawdown': str(peak - equity),
        })

    wins = [Decimal(t['net']) for t in trades if Decimal(t['net']) > 0]
    losses = [Decimal(t['net']) for t in trades if Decimal(t['net']) < 0]

    return {
        'mode': 'backtest',
        'source': request.source,
        'contract_symbol': request.contract_symbol,
        'quantity': quantity,
        'indicator_version': 'supertrend-wilder-v1',
        'trades': trades,
        'equity': curve,
        'indicator': [
            {
                'time': b.time.isoformat(),
                'value': str(x['value']) if x and x['value'] is not None else None,
                'direction': x['direction'] if x else None,
            }
            for b, x in zip(bars, indicator)
        ],
        'events': events,
        'metrics': {
            'net': str(realized - fees),
            'gross': str(realized),
            'costs': str(fees),
            'trades': len(trades),
            'wins': len(wins),
            'losses': len(losses),
            'win_rate': f"{(Decimal(len(wins)) * 100 / len(trades)):.2f}" if trades else None,
            'profit_factor': f"{(sum(wins, ZERO) / abs(sum(losses, ZERO))):.2f}" if losses else None,
            'average_win': f"{(sum(wins, ZERO) / len(wins)):.2f}" if wins else None,
            'average_loss': f"{(sum(losses, ZERO) / len(losses)):.2f}" if losses else None,
            'max_drawdown': str(drawdown),
            'final_equity': str(request.capital + realized - fees),
        },
        'assumptions': [
            f"{'Short only (SELL)' if is_short else 'Long only (BUY)'}; signals use completed bars and execute at next open.",
            'Stop evaluated first when both target and stop occur within the same bar.',
            'Targets and stops measure gross price movement; net result includes configured costs.',
            'Full notional is reserved; no leverage or broker margin model is assumed.',
            'Uploaded data is user-supplied and not independently verified.',
            'No intrabar path, liquidity, partial fills or exchange calendar is modeled.',
        ],
    }
