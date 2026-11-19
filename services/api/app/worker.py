"""Dedicated hybrid paper & Zerodha-live background executor.
- Synthetic sessions execute deterministically for contract & fault-injection testing.
- Real-market sessions across Equity, Index Futures, Index Options, MCX Commodities & Currency
  monitor real market prices (Zerodha Kite Live when connected, else real public feeds),
  trigger user-selected entry conditions simultaneously across multiple instruments, exit on
  Profit Target / Stop Loss / Time Exit / Manual Stop, and record final Profit or Loss.
"""
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select, text

from .auth import audit
from .brokers import BrokerError, BrokerTransportAmbiguous
from .db import Command, Heartbeat, Record, SessionLocal, TradingSession, User
from .domain import Instrument, evaluate_fundamental_filters, pnl, protective_action, reconcile, risk_check, transition
from .fundamental import (
    calculate_user_daily_pnl,
    get_daily_lockout,
    get_fundamental_plan,
    get_ist_now,
    set_daily_lockout,
)
from .market_feed import get_active_kite_adapter, get_live_market_snapshot
from .schemas import StrategyInput
from .live_policy import live_entry_denial

log = logging.getLogger('hermes.worker')
TERMINAL = {'COMPLETED', 'STOPPED', 'FAILED', 'MANUAL_INTERVENTION_REQUIRED'}


def record(db, s, kind, payload):
    db.add(Record(user_id=s.user_id, session_id=s.id, kind=kind, payload=json.dumps(payload)))


def move(db, s, target):
    previous = s.state
    s.state = transition(s.state, target)
    audit(db, s.user_id, 'STATE_TRANSITION', {'from': previous, 'to': target}, s.id)


def alert(db, s, event, extra=None):
    payload = {'event': event, 'mode': 'hybrid'}
    if extra:
        payload.update(extra)
    record(db, s, 'notification', payload)


def _step_synthetic(db, s, cfg: StrategyInput, d: dict, clock: datetime):
    now_ist = get_ist_now(clock)
    today_ist = now_ist.strftime('%Y-%m-%d')
    time_ist = now_ist.strftime('%H:%M')
    plan, plan_saved = get_fundamental_plan(db, s.user_id)
    fundamental_active = plan_saved and plan.active

    if s.state == 'DRAFT':
        move(db, s, 'VALIDATING')
        if not cfg.entry_rule or clock >= cfg.exit_at:
            move(db, s, 'FAILED')
            alert(db, s, 'INVALID_OR_EXPIRED_CONFIGURATION')
            return
        other = db.scalar(
            select(TradingSession)
            .where(
                TradingSession.user_id == s.user_id,
                TradingSession.id != s.id,
                TradingSession.state.not_in(TERMINAL | {'DRAFT'}),
            )
        )
        if other:
            other_cfg = json.loads(other.snapshot or '{}')
            if other_cfg.get('market', 'synthetic') == 'synthetic':
                move(db, s, 'FAILED')
                alert(db, s, 'CONFLICTING_MANAGED_EXPOSURE')
                return
        move(db, s, 'READY')
        move(db, s, 'SCHEDULED')
        d = {
            'tick': 0,
            'quantity': 0,
            'entered': 0,
            'entry_cost': '0',
            'realized': '0',
            'fees': '0',
            'price': None,
            'entry_cancelled': False,
            **d,
        }

    if d.get('emergency') and s.state == 'SCHEDULED':
        move(db, s, 'STOPPED')
        s.data = json.dumps(d)
        return

    if s.state == 'SCHEDULED':
        if clock < cfg.start_at:
            s.data = json.dumps(d)
            return
        if fundamental_active and time_ist < plan.open_time:
            s.data = json.dumps(d)
            return
        move(db, s, 'STARTING')
        move(db, s, 'ACTIVE')
        alert(db, s, 'PAPER_SESSION_ACTIVE')

    d['tick'] = d.get('tick', 0) + 1
    phase = d['tick'] % 80
    price = Decimal('100') + Decimal(min(phase, 80 - phase)) * Decimal('0.25')
    last = clock if cfg.fault != 'stale' else clock - timedelta(seconds=30)
    d['price'] = str(price)
    d['last_tick'] = last.isoformat()
    d['source'] = 'SYNTHETIC'

    quantity = d.get('quantity', 0)
    entry_cost = Decimal(d.get('entry_cost', '0'))
    realized = Decimal(d.get('realized', '0'))
    average = entry_cost / quantity if quantity else Decimal('0')
    unrealized = (price - average) * quantity
    net = realized + unrealized - Decimal(d.get('fees', '0'))
    d.update(
        quantity=quantity,
        entry_cost=str(entry_cost),
        realized=str(realized),
        fees=str(d.get('fees', '0')),
        unrealized=str(unrealized),
        estimated_net=str(net),
        last_reconciliation=clock.isoformat(),
    )

    account = db.get(User, s.user_id)
    action = protective_action(
        net,
        min(cfg.target, Decimal('100000000')),
        min(cfg.max_loss, cfg.per_trade_loss),
        clock,
        cfg.exit_at,
        last,
        d.get('emergency', False) or bool(account and account.disabled),
    )

    if cfg.fault in {'disconnect', 'manual_conflict'}:
        if s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
            move(db, s, 'RECONCILING')
        move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
        d['protective_action'] = cfg.fault.upper()
        alert(db, s, d['protective_action'])
        s.data = json.dumps(d)
        return

    if action == 'STALE_DATA':
        if s.state == 'ACTIVE':
            move(db, s, 'ENTRY_PAUSED')
            alert(db, s, 'STALE_DATA')
        d['protective_action'] = action
        s.data = json.dumps(d)
        return

    if not action and quantity > 0 and cfg.trailing_stop_loss is not None:
        peak_profit = Decimal(str(d.get('peak_profit', '0')))
        if net > peak_profit:
            peak_profit = net
            d['peak_profit'] = str(peak_profit)
        if peak_profit > 0 and (peak_profit - net) >= cfg.trailing_stop_loss:
            action = 'TRAILING_STOP_LOSS'
            d['protective_action'] = 'TRAILING_STOP_LOSS'

    if action and s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
        d['entry_cancelled'] = True
        d['protective_action'] = action
        record(db, s, 'order', {'event': 'ENTRY_CANCELLED', 'filled': d['entered'], 'remaining_cancelled': cfg.quantity - d['entered'], 'mode': 'paper'})
        move(db, s, 'EXITING')
        alert(db, s, action)

    if s.state == 'ACTIVE' and clock >= cfg.stop_entry_at:
        d['entry_cancelled'] = True
        d['protective_action'] = d.get('protective_action') or 'ENTRY_WINDOW_EXPIRED'
        move(db, s, 'ENTRY_PAUSED')

    if s.state == 'ENTRY_PAUSED' and d.get('entry_cancelled') and int(d.get('quantity', 0)) == 0 and int(d.get('entered', 0)) == 0:
        move(db, s, 'EXITING')

    if s.state == 'ACTIVE' and not d['entry_cancelled'] and d['entered'] < cfg.quantity:
        if fundamental_active:
            if get_daily_lockout(db, s.user_id, today_ist):
                d['entry_cancelled'] = True
                move(db, s, 'ENTRY_PAUSED')
                s.data = json.dumps(d)
                return
            if time_ist < plan.open_time or time_ist >= plan.close_time:
                d['entry_cancelled'] = True
                d['protective_action'] = 'OUTSIDE_SESSION_HOURS'
                move(db, s, 'ENTRY_PAUSED')
                alert(db, s, 'OUTSIDE_SESSION_HOURS')
                s.data = json.dumps(d)
                return
            if plan.volume_enabled or plan.ma_enabled:
                filters_ok, filter_err = evaluate_fundamental_filters(
                    plan.volume_enabled,
                    plan.minimum_volume,
                    plan.ma_enabled,
                    plan.ma_period,
                    cfg.candles,
                    price,
                )
                if not filters_ok:
                    d['entry_cancelled'] = True
                    d['protective_action'] = filter_err
                    move(db, s, 'ENTRY_PAUSED')
                    alert(db, s, f'FUNDAMENTAL_FILTER_REJECTED:{filter_err}')
                    s.data = json.dumps(d)
                    return

        rule = cfg.entry_rule
        signal = (price >= rule.threshold if rule.operator == 'gte' else price <= rule.threshold)
        if signal and d['tick'] > cfg.latency_ticks:
            instrument = Instrument('SYNTHETIC-OPTION', 1, Decimal('0.05'), clock.date() + timedelta(days=7), clock)
            execution = price + cfg.slippage
            try:
                instrument.validate(cfg.quantity, execution, clock)
                risk_check('CE', 'BUY', cfg.quantity, execution, 1000, cfg.max_position_value, Decimal('100000'))
            except ValueError as error:
                d['entry_cancelled'] = True
                d['protective_action'] = str(error)
                move(db, s, 'ENTRY_PAUSED')
                alert(db, s, 'RISK_REJECTED')
            else:
                if cfg.fault in {'reject', 'margin'}:
                    d['entry_cancelled'] = True
                    move(db, s, 'ENTRY_PAUSED')
                    record(db, s, 'order', {'state': 'REJECTED', 'reason': cfg.fault, 'mode': 'paper'})
                    alert(db, s, 'ORDER_REJECTED')
                elif cfg.fault == 'timeout':
                    record(db, s, 'order', {'state': 'AMBIGUOUS', 'mode': 'paper'})
                    move(db, s, 'RECONCILING')
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'AMBIGUOUS_SUBMISSION_NO_RETRY')
                else:
                    fill = min(cfg.fill_quantity, cfg.quantity - d['entered'])
                    d['entered'] += fill
                    d['quantity'] += fill
                    d['entry_cost'] = str(Decimal(d['entry_cost']) + execution * fill)
                    d['fees'] = str(Decimal(d['fees']) + cfg.fees_per_fill)
                    record(db, s, 'trade', {'side': 'BUY', 'quantity': fill, 'price': str(execution), 'fees': str(cfg.fees_per_fill), 'source': 'SYNTHETIC'})
                    record(db, s, 'order', {'side': 'BUY', 'state': 'COMPLETE' if d['entered'] == cfg.quantity else 'PARTIALLY_FILLED', 'filled': d['entered'], 'quantity': cfg.quantity, 'mode': 'paper'})

    if s.state in {'EXITING', 'RECONCILING'}:
        if s.state == 'EXITING':
            move(db, s, 'RECONCILING')
        if d['quantity']:
            fill = min(cfg.fill_quantity, d['quantity'])
            execution = price - cfg.slippage
            avg = Decimal(d['entry_cost']) / d['quantity']
            d['quantity'] -= fill
            d['entry_cost'] = str(avg * d['quantity'])
            d['realized'] = str(Decimal(d['realized']) + (execution - avg) * fill)
            d['fees'] = str(Decimal(d['fees']) + cfg.fees_per_fill)
            record(db, s, 'trade', {'side': 'SELL', 'quantity': fill, 'price': str(execution), 'fees': str(cfg.fees_per_fill), 'source': 'SYNTHETIC'})
            record(db, s, 'order', {'side': 'SELL', 'state': 'COMPLETE' if d['quantity'] == 0 else 'PARTIALLY_FILLED', 'residual': d['quantity'], 'mode': 'paper'})
        move(db, s, reconcile(d['quantity'], d['quantity'], False, False))
        if s.state == 'COMPLETED':
            d['closed_at'] = d.get('closed_at') or clock.isoformat()
            if d.get('entered', 0) == 0 or d.get('entry_cancelled'):
                d['outcome'] = 'CANCELLED'
            else:
                final_net = Decimal(d['realized']) - Decimal(d['fees'])
                d['outcome'] = 'PROFIT' if final_net > 0 else 'LOSS' if final_net < 0 else 'BREAKEVEN'
            alert(db, s, 'FLAT_CONFIRMED_IN_SIMULATION')

    quantity = d['quantity']
    average = Decimal(d['entry_cost']) / quantity if quantity else Decimal('0')
    d['unrealized'] = str((price - average) * quantity)
    d['estimated_net'] = str(Decimal(d['realized']) + Decimal(d['unrealized']) - Decimal(d['fees']))
    s.data = json.dumps(d)


def _condition_triggered(cfg: StrategyInput, price: Decimal, st_direction: int | None) -> bool:
    if cfg.condition_type == 'IMMEDIATE':
        return True
    if cfg.condition_type == 'SUPERTREND_BULLISH':
        return st_direction == 1
    if cfg.condition_type == 'SUPERTREND_BEARISH':
        return st_direction == -1
    if cfg.entry_rule:
        return price >= cfg.entry_rule.threshold if cfg.entry_rule.operator == 'gte' else price <= cfg.entry_rule.threshold
    return False


def _execute_kite_market_order(adapter, cfg: StrategyInput, tradingsymbol: str, tx_side: str, quantity: int, session_id: str, fallback_price: Decimal) -> tuple[bool, Decimal, str | None, str | None]:
    """Place a single Zerodha order without blind retries on failure.
    For Options (where Zerodha rejects MARKET orders), uses a marketable LIMIT order at or beyond LTP."""
    tag = session_id.replace('-', '')[:20]
    is_option = (
        cfg.market in {'index-options'}
        or cfg.contract_type in {'call', 'put'}
        or bool(cfg.option_type)
        or tradingsymbol.endswith(('CE', 'PE'))
    )
    order_params = {
        'live_confirmed': True,
        'variety': 'regular',
        'exchange': cfg.exchange,
        'tradingsymbol': tradingsymbol,
        'transaction_type': tx_side,
        'quantity': quantity,
        'product': cfg.product,
        'validity': 'DAY',
        'tag': tag,
    }
    if is_option:
        tick = Decimal('0.05')
        buffer = max(cfg.slippage, Decimal('2.0'), fallback_price * Decimal('0.05'))
        if tx_side == 'BUY':
            limit_p = ((fallback_price + buffer) / tick).quantize(Decimal('1')) * tick
        else:
            raw_p = max(Decimal('0.05'), fallback_price - buffer)
            limit_p = ((raw_p) / tick).quantize(Decimal('1')) * tick
        order_params['order_type'] = 'LIMIT'
        order_params['price'] = str(limit_p)
    else:
        order_params['order_type'] = 'MARKET'
        order_params['market_protection'] = '-1'

    resp = adapter.place_order(**order_params)
    order_id = str(resp.get('order_id') or '')
    exec_price = fallback_price
    if order_id:
        for _ in range(3):
            try:
                hist = adapter.order_history(order_id)
                if isinstance(hist, list) and hist:
                    last_o = hist[-1]
                    avg_raw = last_o.get('average_price')
                    if avg_raw and Decimal(str(avg_raw)) > 0:
                        exec_price = Decimal(str(avg_raw))
                    status = last_o.get('status')
                    if status == 'REJECTED':
                        return False, exec_price, order_id, last_o.get('status_message') or 'Broker rejected order'
                    if status == 'COMPLETE':
                        return True, exec_price, order_id, None
            except Exception:
                pass
            time.sleep(0.2)
    return True, exec_price, order_id or None, None


def _step_real_market(db, s, cfg: StrategyInput, d: dict, clock: datetime):
    now_ist = get_ist_now(clock)
    today_ist = now_ist.strftime('%Y-%m-%d')
    time_ist = now_ist.strftime('%H:%M')
    plan, plan_saved = get_fundamental_plan(db, s.user_id)
    fundamental_active = plan_saved and plan.active

    if s.state == 'DRAFT':
        move(db, s, 'VALIDATING')
        if clock >= cfg.exit_at or (cfg.condition_type in {'PRICE_GTE', 'PRICE_LTE'} and not cfg.entry_rule):
            move(db, s, 'FAILED')
            alert(db, s, 'INVALID_OR_EXPIRED_CONFIGURATION')
            s.data = json.dumps(d)
            return
        move(db, s, 'READY')
        move(db, s, 'SCHEDULED')
        d = {
            'tick': 0,
            'quantity': 0,
            'entered': 0,
            'entry_cost': '0',
            'realized': '0',
            'fees': '0',
            'price': None,
            'entry_price': None,
            'exit_price': None,
            'tradingsymbol': cfg.tradingsymbol or cfg.symbol,
            'mode': cfg.mode,
            'entry_cancelled': False,
            **d,
        }

    if d.get('emergency') and s.state == 'SCHEDULED':
        move(db, s, 'STOPPED')
        s.data = json.dumps(d)
        return

    if s.state == 'SCHEDULED':
        if clock < cfg.start_at:
            s.data = json.dumps(d)
            return
        if fundamental_active and time_ist < plan.open_time:
            s.data = json.dumps(d)
            return
        move(db, s, 'STARTING')
        move(db, s, 'ACTIVE')
        alert(db, s, f'AUTO_TRADE_MONITORING:{cfg.mode.upper()}', {'symbol': cfg.symbol, 'condition': cfg.condition_type})

    kite_adapter, _ = get_active_kite_adapter(db, s.user_id)
    snap = get_live_market_snapshot(
        market=cfg.market,
        symbol=cfg.symbol,
        interval=cfg.timeframe,
        expiry=cfg.expiry,
        strike=float(cfg.strike) if cfg.strike is not None else None,
        option_type=cfg.option_type,
        kite_adapter=kite_adapter,
        atr_period=cfg.atr_period,
        st_multiplier=cfg.st_multiplier,
    )

    if not snap.get('feed_ok') or snap.get('price') is None:
        d['feed_warning'] = 'FEED_UNAVAILABLE'
        s.data = json.dumps(d)
        return

    d.pop('feed_warning', None)
    price = Decimal(str(snap['price']))
    resolved_tsym = snap.get('tradingsymbol') or cfg.tradingsymbol or cfg.symbol
    d['tick'] = d.get('tick', 0) + 1
    d['price'] = str(price)
    d['tradingsymbol'] = resolved_tsym
    d['source'] = snap.get('source')
    d['st_direction'] = snap.get('st_direction')
    d['supertrend_value'] = snap.get('supertrend_value')
    d['last_tick'] = clock.isoformat()
    d['last_reconciliation'] = clock.isoformat()

    quantity = int(d.get('quantity', 0))
    entry_cost = Decimal(d.get('entry_cost', '0'))
    realized = Decimal(d.get('realized', '0'))
    fees = Decimal(d.get('fees', '0'))
    avg_entry = (entry_cost / quantity) if quantity else Decimal('0')

    sign = Decimal('1') if cfg.side == 'BUY' else Decimal('-1')
    unrealized = ((price - avg_entry) * quantity * sign) if quantity else Decimal('0')
    net = realized + unrealized - fees
    d.update(
        quantity=quantity,
        entry_cost=str(entry_cost),
        realized=str(realized),
        fees=str(fees),
        unrealized=str(unrealized),
        estimated_net=str(net),
    )

    account = db.get(User, s.user_id)
    account_disabled = bool(account and account.disabled)
    if cfg.mode == 'live' and not kite_adapter and quantity > 0:
        move(db, s, 'RECONCILING')
        move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
        d['protective_action'] = 'BROKER_DISCONNECTED_DURING_OPEN_POSITION'
        alert(db, s, 'BROKER_DISCONNECTED_DURING_OPEN_POSITION')
        s.data = json.dumps(d)
        return

    action = protective_action(
        net,
        min(cfg.target, Decimal('100000000')),
        cfg.max_loss,
        clock,
        cfg.exit_at,
        clock,
        d.get('emergency', False) or account_disabled,
    )

    # Do not wait to trigger profit/loss exits unless already in position; time/emergency always stops waiting entry
    if action in {'PROFIT_TARGET', 'MAXIMUM_LOSS'} and quantity == 0:
        action = None

    # Trailing Stop Loss evaluation
    if not action and quantity > 0 and cfg.trailing_stop_loss is not None:
        peak_profit = Decimal(str(d.get('peak_profit', '0')))
        if net > peak_profit:
            peak_profit = net
            d['peak_profit'] = str(peak_profit)
        if peak_profit > 0 and (peak_profit - net) >= cfg.trailing_stop_loss:
            action = 'TRAILING_STOP_LOSS'
            d['protective_action'] = 'TRAILING_STOP_LOSS'

    if action and s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
        d['entry_cancelled'] = True
        d['protective_action'] = action
        if quantity == 0:
            move(db, s, 'EXITING')
        else:
            move(db, s, 'EXITING')
        alert(db, s, action, {'symbol': resolved_tsym, 'net': str(net)})

    if s.state == 'ACTIVE' and clock >= cfg.stop_entry_at and d.get('entered', 0) == 0:
        d['entry_cancelled'] = True
        d['protective_action'] = d.get('protective_action') or 'ENTRY_WINDOW_EXPIRED'
        move(db, s, 'ENTRY_PAUSED')

    if s.state == 'ENTRY_PAUSED' and d.get('entry_cancelled') and int(d.get('quantity', 0)) == 0 and int(d.get('entered', 0)) == 0:
        move(db, s, 'EXITING')

    # Entry evaluation when waiting for signal
    if s.state == 'ACTIVE' and not d.get('entry_cancelled') and d.get('entered', 0) == 0:
        if live_entry_denial(cfg, account):
            d['entry_cancelled'] = True
            d['protective_action'] = 'LIVE_ENTRY_DISABLED'
            move(db, s, 'ENTRY_PAUSED')
            alert(db, s, 'LIVE_ENTRY_DISABLED')
            s.data = json.dumps(d)
            return
        if fundamental_active:
            if get_daily_lockout(db, s.user_id, today_ist):
                d['entry_cancelled'] = True
                move(db, s, 'ENTRY_PAUSED')
                s.data = json.dumps(d)
                return
            if time_ist < plan.open_time or time_ist >= plan.close_time:
                d['entry_cancelled'] = True
                d['protective_action'] = 'OUTSIDE_SESSION_HOURS'
                move(db, s, 'ENTRY_PAUSED')
                alert(db, s, 'OUTSIDE_SESSION_HOURS')
                s.data = json.dumps(d)
                return

        if _condition_triggered(cfg, price, snap.get('st_direction')):
            if cfg.mode == 'live':
                if not kite_adapter or not cfg.confirm_live:
                    d['entry_cancelled'] = True
                    d['protective_action'] = 'BROKER_DISCONNECTED'
                    move(db, s, 'ENTRY_PAUSED')
                    alert(db, s, 'BROKER_DISCONNECTED')
                    s.data = json.dumps(d)
                    return
                try:
                    ok, execution, order_id, err_msg = _execute_kite_market_order(
                        kite_adapter, cfg, resolved_tsym, cfg.side, cfg.quantity, s.id, price
                    )
                except BrokerTransportAmbiguous as e:
                    record(db, s, 'order', {'state': 'AMBIGUOUS', 'side': cfg.side, 'tradingsymbol': resolved_tsym, 'mode': 'live', 'error': str(e)})
                    move(db, s, 'RECONCILING')
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'AMBIGUOUS_SUBMISSION_NO_RETRY', {'error': str(e)})
                    s.data = json.dumps(d)
                    return
                except BrokerError as e:
                    d['entry_cancelled'] = True
                    d['protective_action'] = f'ORDER_REJECTED: {e}'
                    move(db, s, 'ENTRY_PAUSED')
                    record(db, s, 'order', {'state': 'REJECTED', 'side': cfg.side, 'tradingsymbol': resolved_tsym, 'reason': str(e), 'mode': 'live'})
                    alert(db, s, 'ORDER_REJECTED', {'reason': str(e)})
                    s.data = json.dumps(d)
                    return
                except Exception as e:
                    record(db, s, 'order', {'state': 'AMBIGUOUS', 'side': cfg.side, 'tradingsymbol': resolved_tsym, 'mode': 'live', 'error': str(e)})
                    move(db, s, 'RECONCILING')
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'AMBIGUOUS_SUBMISSION_NO_RETRY', {'error': str(e)})
                    s.data = json.dumps(d)
                    return
                if not ok:
                    d['entry_cancelled'] = True
                    d['protective_action'] = err_msg or 'ORDER_REJECTED'
                    move(db, s, 'ENTRY_PAUSED')
                    record(db, s, 'order', {'state': 'REJECTED', 'side': cfg.side, 'tradingsymbol': resolved_tsym, 'reason': err_msg, 'mode': 'live'})
                    alert(db, s, 'ORDER_REJECTED', {'reason': err_msg})
                    s.data = json.dumps(d)
                    return
            else:
                execution = price + cfg.slippage if cfg.side == 'BUY' else max(Decimal('0.05'), price - cfg.slippage)
                order_id = f'PAPER-{s.id[:8]}'

            d['entered'] = cfg.quantity
            d['quantity'] = cfg.quantity
            d['entry_price'] = str(execution)
            d['entry_cost'] = str(execution * cfg.quantity)
            d['entry_time'] = clock.isoformat()
            d['fees'] = str(Decimal(d['fees']) + cfg.fees_per_fill)
            d['broker_order_id'] = order_id
            record(
                db,
                s,
                'trade',
                {
                    'side': cfg.side,
                    'tradingsymbol': resolved_tsym,
                    'quantity': cfg.quantity,
                    'price': str(execution),
                    'fees': str(cfg.fees_per_fill),
                    'source': snap.get('source'),
                    'mode': cfg.mode,
                },
            )
            record(
                db,
                s,
                'order',
                {
                    'side': cfg.side,
                    'tradingsymbol': resolved_tsym,
                    'state': 'COMPLETE',
                    'filled': cfg.quantity,
                    'quantity': cfg.quantity,
                    'price': str(execution),
                    'order_id': order_id,
                    'mode': cfg.mode,
                },
            )
            alert(db, s, f'ENTRY_FILLED:{cfg.side}', {'symbol': resolved_tsym, 'price': str(execution), 'mode': cfg.mode})

    # Exit execution when target, loss, time exit, or emergency stop triggers
    if s.state in {'EXITING', 'RECONCILING'}:
        if s.state == 'EXITING':
            move(db, s, 'RECONCILING')
        open_qty = int(d.get('quantity', 0))
        if open_qty > 0:
            exit_side = 'SELL' if cfg.side == 'BUY' else 'BUY'
            if cfg.mode == 'live':
                if not kite_adapter:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'BROKER_DISCONNECTED_ON_EXIT')
                    s.data = json.dumps(d)
                    return
                try:
                    ok, exec_exit, exit_oid, err_msg = _execute_kite_market_order(
                        kite_adapter, cfg, resolved_tsym, exit_side, open_qty, s.id, price
                    )
                except BrokerTransportAmbiguous as e:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'AMBIGUOUS_EXIT_NO_RETRY', {'error': str(e)})
                    s.data = json.dumps(d)
                    return
                except BrokerError as e:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    d['protective_action'] = f'EXIT_REJECTED: {e}'
                    record(db, s, 'order', {'state': 'REJECTED', 'side': exit_side, 'tradingsymbol': resolved_tsym, 'reason': str(e), 'mode': 'live'})
                    alert(db, s, 'EXIT_ORDER_REJECTED', {'reason': str(e)})
                    s.data = json.dumps(d)
                    return
                except Exception as e:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'AMBIGUOUS_EXIT_NO_RETRY', {'error': str(e)})
                    s.data = json.dumps(d)
                    return
                if not ok:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    d['protective_action'] = err_msg or 'EXIT_ORDER_REJECTED'
                    alert(db, s, 'EXIT_ORDER_REJECTED')
                    s.data = json.dumps(d)
                    return
            else:
                exec_exit = max(Decimal('0.05'), price - cfg.slippage) if exit_side == 'SELL' else price + cfg.slippage
                exit_oid = f'PAPER-EXIT-{s.id[:8]}'

            avg_in = Decimal(d['entry_cost']) / open_qty
            pnl_step = (exec_exit - avg_in) * open_qty if cfg.side == 'BUY' else (avg_in - exec_exit) * open_qty
            d['quantity'] = 0
            d['entry_cost'] = '0'
            d['exit_price'] = str(exec_exit)
            d['closed_at'] = clock.isoformat()
            d['realized'] = str(Decimal(d['realized']) + pnl_step)
            d['fees'] = str(Decimal(d['fees']) + cfg.fees_per_fill)
            record(
                db,
                s,
                'trade',
                {
                    'side': exit_side,
                    'tradingsymbol': resolved_tsym,
                    'quantity': open_qty,
                    'price': str(exec_exit),
                    'fees': str(cfg.fees_per_fill),
                    'source': snap.get('source'),
                    'mode': cfg.mode,
                },
            )
            record(
                db,
                s,
                'order',
                {
                    'side': exit_side,
                    'tradingsymbol': resolved_tsym,
                    'state': 'COMPLETE',
                    'filled': open_qty,
                    'residual': 0,
                    'price': str(exec_exit),
                    'order_id': exit_oid,
                    'mode': cfg.mode,
                },
            )

        move(db, s, reconcile(int(d['quantity']), int(d['quantity']), False, False))
        final_net = Decimal(d['realized']) - Decimal(d['fees'])
        if s.state == 'COMPLETED':
            d['closed_at'] = d.get('closed_at') or clock.isoformat()
            if d.get('entered', 0) == 0 or d.get('entry_cancelled'):
                d['outcome'] = 'CANCELLED'
            else:
                d['outcome'] = 'PROFIT' if final_net > 0 else 'LOSS' if final_net < 0 else 'BREAKEVEN'
            alert(
                db,
                s,
                'TRADE_PROFIT' if final_net > 0 else 'TRADE_LOSS' if final_net < 0 else 'TRADE_CANCELLED',
                {'symbol': resolved_tsym, 'net': str(final_net), 'reason': d.get('protective_action')},
            )

    final_qty = int(d.get('quantity', 0))
    final_avg = Decimal(d.get('entry_cost', '0')) / final_qty if final_qty else Decimal('0')
    d['unrealized'] = str(((price - final_avg) * final_qty * sign) if final_qty else Decimal('0'))
    d['estimated_net'] = str(Decimal(d.get('realized', '0')) + Decimal(d['unrealized']) - Decimal(d.get('fees', '0')))
    s.data = json.dumps(d)


def step(db, s, clock):
    if s.state in TERMINAL:
        return
    cfg = StrategyInput.model_validate_json(s.snapshot)
    d = json.loads(s.data)
    if cfg.market == 'synthetic':
        _step_synthetic(db, s, cfg, d, clock)
    else:
        _step_real_market(db, s, cfg, d, clock)


def apply_fundamental_account_checks(db, user_id, today_ist, time_ist, plan, sessions):
    """Enforces account-wide daily guardrails across all sessions of user_id."""
    lockout = get_daily_lockout(db, user_id, today_ist)
    if lockout:
        for s in sessions:
            if s.user_id == user_id and s.state not in TERMINAL:
                d = json.loads(s.data)
                d['entry_cancelled'] = True
                d['protective_action'] = lockout['reason']
                s.data = json.dumps(d)
                if s.state == 'SCHEDULED':
                    move(db, s, 'STOPPED')
                elif s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
                    move(db, s, 'EXITING')
        return

    if time_ist >= plan.close_time:
        for s in sessions:
            if s.user_id == user_id and s.state not in TERMINAL:
                d = json.loads(s.data)
                d['entry_cancelled'] = True
                d['protective_action'] = 'SQUARE_OFF'
                s.data = json.dumps(d)
                alert(db, s, 'SQUARE_OFF')
                if s.state == 'SCHEDULED':
                    move(db, s, 'STOPPED')
                elif s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
                    move(db, s, 'EXITING')
        return

    pnl_info = calculate_user_daily_pnl(db, user_id, today_ist)
    daily_net = Decimal(pnl_info['net'])
    if daily_net >= plan.daily_target:
        reason = 'DAILY_TARGET_REACHED'
        set_daily_lockout(db, user_id, today_ist, reason, daily_net, plan.daily_target, plan.daily_loss)
        for s in sessions:
            if s.user_id == user_id and s.state not in TERMINAL:
                d = json.loads(s.data)
                d['entry_cancelled'] = True
                d['protective_action'] = reason
                s.data = json.dumps(d)
                alert(db, s, reason)
                if s.state == 'SCHEDULED':
                    move(db, s, 'STOPPED')
                elif s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
                    move(db, s, 'EXITING')
    elif daily_net <= -plan.daily_loss:
        reason = 'DAILY_LOSS_LIMIT_REACHED'
        set_daily_lockout(db, user_id, today_ist, reason, daily_net, plan.daily_target, plan.daily_loss)
        for s in sessions:
            if s.user_id == user_id and s.state not in TERMINAL:
                d = json.loads(s.data)
                d['entry_cancelled'] = True
                d['protective_action'] = reason
                s.data = json.dumps(d)
                alert(db, s, reason)
                if s.state == 'SCHEDULED':
                    move(db, s, 'STOPPED')
                elif s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
                    move(db, s, 'EXITING')


def run_once(recover=False):
    with SessionLocal.begin() as db:
        if db.bind.dialect.name == 'postgresql':
            if not db.scalar(text('SELECT pg_try_advisory_xact_lock(72193624)')):
                return False
        clock = datetime.now(timezone.utc)
        now_ist = get_ist_now(clock)
        today_ist = now_ist.strftime('%Y-%m-%d')
        time_ist = now_ist.strftime('%H:%M')

        db.merge(Heartbeat(id='paper-worker', updated=clock.isoformat()))
        sessions = list(
            db.scalars(
                select(TradingSession)
                .where(TradingSession.state.not_in(TERMINAL))
                .with_for_update()
            )
        )

        user_ids = {s.user_id for s in sessions}
        for uid in user_ids:
            lockout = get_daily_lockout(db, uid, today_ist)
            if lockout:
                for s in sessions:
                    if s.user_id == uid and s.state not in TERMINAL:
                        d = json.loads(s.data)
                        d['entry_cancelled'] = True
                        d['protective_action'] = lockout['reason']
                        s.data = json.dumps(d)
                        if s.state == 'SCHEDULED':
                            move(db, s, 'STOPPED')
                        elif s.state in {'ACTIVE', 'ENTRY_PAUSED'}:
                            move(db, s, 'EXITING')
                continue
            plan, plan_saved = get_fundamental_plan(db, uid)
            if plan_saved and plan.active:
                apply_fundamental_account_checks(db, uid, today_ist, time_ist, plan, sessions)

        for s in sessions:
            if recover and s.state in {'ACTIVE', 'ENTRY_PAUSED', 'EXITING', 'RECONCILING', 'STARTING'}:
                if s.state != 'RECONCILING':
                    move(db, s, 'RECONCILING')
                d = json.loads(s.data)
                d['entry_cancelled'] = True
                d['protective_action'] = 'WORKER_RECOVERY'
                s.data = json.dumps(d)
                audit(db, s.user_id, 'RECOVERY_RECONCILIATION', session_id=s.id)
            step(db, s, clock)

        for uid in user_ids:
            plan, plan_saved = get_fundamental_plan(db, uid)
            if plan_saved and plan.active:
                apply_fundamental_account_checks(db, uid, today_ist, time_ist, plan, sessions)

        for command in db.scalars(select(Command).where(Command.done == False)):
            command.done = True
    return True


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    while True:
        try:
            run_once(recover=False)
        except Exception:
            log.exception('Worker loop iteration failed')
        time.sleep(2)


if __name__ == '__main__':
    main()
