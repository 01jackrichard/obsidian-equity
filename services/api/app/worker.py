"""Dedicated hybrid paper & Zerodha-live background executor.
- Synthetic sessions execute deterministically for contract & fault-injection testing.
- Real-market sessions across Equity, Index Futures, Index Options, MCX Commodities & Currency
  monitor real market prices (Zerodha Kite Live when connected, else real public feeds),
  trigger user-selected entry conditions simultaneously across multiple instruments, exit on
  Profit Target / Stop Loss / Time Exit / Manual Stop, and record final Profit or Loss.
"""
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select, text
from sqlalchemy.orm import load_only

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
from .gtt_helper import (
    place_safety_gtt,
    cancel_safety_gtt,
    cancel_or_reconcile_safety_gtt,
    is_gtt_supported,
    is_gtt_eligible,
)

log = logging.getLogger('hermes.worker')
TERMINAL = {'COMPLETED', 'STOPPED', 'FAILED', 'MANUAL_INTERVENTION_REQUIRED'}


def _get_account_status(db, user_id: str):
    """Load only non-secret account fields required by least-privilege execution_agent role."""
    return db.scalar(
        select(User)
        .options(load_only(User.id, User.disabled, User.role))
        .where(User.id == user_id)
    )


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

    account = _get_account_status(db, s.user_id)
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
        if quantity == 0 and int(d.get('entered', 0)) == 0:
            d['entry_cancelled'] = True
        d['protective_action'] = action
        if cfg.quantity > d['entered']:
            record(db, s, 'order', {'event': 'ENTRY_CANCELLED', 'filled': d['entered'], 'remaining_cancelled': cfg.quantity - d['entered'], 'mode': 'paper'})
        move(db, s, 'EXITING')
        alert(db, s, action)

    if s.state == 'ACTIVE' and clock >= cfg.stop_entry_at:
        d['entry_cancelled'] = True
        d['protective_action'] = d.get('protective_action') or 'ENTRY_WINDOW_EXPIRED'
        move(db, s, 'ENTRY_PAUSED')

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
            if int(d.get('entered', 0)) == 0:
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


MA_CROSS_PERIODS: dict[str, tuple[int, int]] = {
    'MA_CROSS_9_26': (9, 26),
    'MA_CROSS_10_31': (10, 31),
    'MA_CROSS_10_50': (10, 50),
    'MA_CROSS_20_50': (20, 50),
    'MA_CROSS_50_100': (50, 100),
    'MA_CROSS_100_200': (100, 200),
}


def _ma_cross_triggered(bars: list[dict] | None, fast: int, slow: int, side: str) -> bool:
    if not bars or len(bars) < slow + 1:
        return False
    closes = [Decimal(str(b['close'])) for b in bars if b.get('close') is not None]
    if len(closes) < slow + 1:
        return False
    prev_fast = sum(closes[-1 - fast:-1]) / fast
    prev_slow = sum(closes[-1 - slow:-1]) / slow
    curr_fast = sum(closes[-fast:]) / fast
    curr_slow = sum(closes[-slow:]) / slow
    if side == 'BUY':
        return prev_fast <= prev_slow and curr_fast > curr_slow
    return prev_fast >= prev_slow and curr_fast < curr_slow


TIMEFRAME_SECONDS: dict[str, int] = {
    '1m': 60, '2m': 120, '3m': 180, '4m': 240, '5m': 300, '15m': 900, '30m': 1800,
    '1h': 3600, '2h': 7200, '3h': 10800, '4h': 14400,
    '1d': 86400, '1w': 604800, '1mo': 2592000, '3mo': 7776000, '4mo': 10368000, '6mo': 15552000, '12mo': 31536000,
}


def _previous_closed_bar(bars: list[dict] | None, timeframe: str, clock: datetime | None = None) -> dict | None:
    """Return the most recent closed candle on the given timeframe."""
    if not bars:
        return None
    if clock is not None and bars[-1].get('time'):
        try:
            last_start = datetime.fromisoformat(str(bars[-1]['time']))
            if last_start.tzinfo is None:
                last_start = last_start.replace(tzinfo=clock.tzinfo)
            tf_sec = TIMEFRAME_SECONDS.get(timeframe, 300)
            if clock >= last_start + timedelta(seconds=tf_sec):
                return bars[-1]
        except Exception:
            pass
    if len(bars) < 2:
        return None
    return bars[-2]


def _condition_triggered(
    cfg: StrategyInput,
    price: Decimal,
    st_direction: int | None,
    bars: list[dict] | None = None,
    clock: datetime | None = None,
    volume: int | None = None,
) -> bool:
    if cfg.min_volume is not None:
        current_vol = volume if volume is not None and volume > 0 else (
            int(bars[-1].get('volume') or 0) if bars and bars[-1].get('volume') is not None else 0
        )
        if current_vol < cfg.min_volume:
            return False
    if cfg.condition_type == 'IMMEDIATE':
        return True
    if cfg.condition_type in MA_CROSS_PERIODS:
        fast, slow = MA_CROSS_PERIODS[cfg.condition_type]
        return _ma_cross_triggered(bars, fast, slow, cfg.side)
    if cfg.condition_type in {'CANDLE_BREAKOUT', 'HIGH_BREAKOUT', 'LOW_BREAKOUT'}:
        prev_bar = _previous_closed_bar(bars, cfg.timeframe, clock)
        if not prev_bar:
            return False
        check_high = cfg.condition_type == 'HIGH_BREAKOUT' or (cfg.condition_type == 'CANDLE_BREAKOUT' and cfg.side == 'BUY')
        if check_high:
            prev_high = prev_bar.get('high')
            return prev_high is not None and price > Decimal(str(prev_high))
        prev_low = prev_bar.get('low')
        return prev_low is not None and price < Decimal(str(prev_low))
    if cfg.condition_type == 'SUPERTREND_BULLISH':
        return st_direction == 1
    if cfg.condition_type == 'SUPERTREND_BEARISH':
        return st_direction == -1
    if cfg.entry_rule:
        return price >= cfg.entry_rule.threshold if cfg.entry_rule.operator == 'gte' else price <= cfg.entry_rule.threshold
    return False


def _sync_broker_order(adapter, order_id: str, fallback_price: Decimal) -> dict:
    """Query Zerodha order history and extract latest status, filled qty, pending qty, avg price."""
    try:
        hist = adapter.order_history(order_id)
        if isinstance(hist, list) and hist:
            last_o = hist[-1]
            status = str(last_o.get('status') or 'UNKNOWN').upper()
            filled_qty = int(last_o.get('filled_quantity') or 0)
            pending_qty = int(last_o.get('pending_quantity') or 0)
            total_qty = int(last_o.get('quantity') or (filled_qty + pending_qty))
            avg_p = last_o.get('average_price')
            avg_decimal = Decimal(str(avg_p)) if avg_p and Decimal(str(avg_p)) > 0 else fallback_price
            return {
                'status': status,
                'filled_quantity': filled_qty,
                'pending_quantity': pending_qty,
                'total_quantity': total_qty,
                'average_price': avg_decimal,
                'status_message': last_o.get('status_message') or '',
                'order_timestamp': str(last_o.get('order_timestamp') or ''),
            }
    except Exception as e:
        log.warning(f"Failed to fetch order history for {order_id}: {e}")
    return {
        'status': 'UNKNOWN',
        'filled_quantity': 0,
        'pending_quantity': 0,
        'total_quantity': 0,
        'average_price': fallback_price,
        'status_message': 'Order status check failed',
        'order_timestamp': '',
    }


def _find_broker_order_by_tag(adapter, tag: str) -> dict | None:
    """Find today's order on Zerodha matching the unique tag (for idempotency and recovery)."""
    try:
        if not hasattr(adapter, 'orders'):
            return None
        orders = adapter.orders()
        if isinstance(orders, list):
            for o in orders:
                if str(o.get('tag') or '') == tag:
                    return o
    except Exception:
        pass
    return None


def _verify_execution_ownership(db, *, for_live_broker: bool = False) -> tuple[bool, str]:
    """Verify distributed execution-lease ownership for both local agents and the cloud worker.

    - When AGENT_DEVICE_ID is set (local agent): requires an unexpired execution_lease
      matching AGENT_DEVICE_ID (and AGENT_FENCING_TOKEN if set).
    - When AGENT_DEVICE_ID is unset (cloud Railway worker): yields whenever an active
      execution_lease is held by a local agent, and for live broker orders also yields
      whenever any non-revoked execution_device is registered.
    """
    if db is None:
        return True, 'no-db'

    latest_lease_rec = db.scalar(
        select(Record)
        .where(Record.kind == 'execution_lease')
        .order_by(Record.created.desc())
        .limit(1)
    )
    lease_holder = None
    lease_exp = datetime(1970, 1, 1, tzinfo=timezone.utc)
    lease_fencing = 0
    if latest_lease_rec:
        try:
            ldata = json.loads(latest_lease_rec.payload)
            lease_holder = ldata.get('active_device_id')
            lease_exp = datetime.fromisoformat(ldata.get('expires_at', '1970-01-01T00:00:00+00:00'))
            lease_fencing = int(ldata.get('fencing_token', 0) or 0)
        except Exception as le:
            log.warning(f"Error parsing execution lease: {le}")
            return False, f"Invalid execution lease payload: {le}"

    now_utc = datetime.now(timezone.utc)
    lease_active = bool(lease_holder and lease_exp > now_utc)
    agent_device_id = os.getenv('AGENT_DEVICE_ID')

    if agent_device_id:
        if not lease_active or lease_holder != agent_device_id:
            return False, (
                f"Device {agent_device_id} lost execution ownership immediately before order submission "
                f"(Active lease holder: {lease_holder}, Expires: {lease_exp})."
            )
        expected_fencing = os.getenv('AGENT_FENCING_TOKEN')
        if expected_fencing and lease_fencing < int(expected_fencing):
            return False, (
                f"Stale fencing token {expected_fencing} < current {lease_fencing} for device {agent_device_id}."
            )
        if for_live_broker:
            whitelisted_ip = os.getenv('AGENT_WHITELISTED_IP')
            current_ip = os.getenv('AGENT_PUBLIC_IP')
            if whitelisted_ip and current_ip != whitelisted_ip:
                return False, (
                    f"Outbound public IPv4 mismatch (detected={current_ip or 'Unknown'}, "
                    f"whitelisted={whitelisted_ip}). Blocking live broker order."
                )
        return True, 'local-leader'

    # Cloud worker (AGENT_DEVICE_ID unset)
    if lease_active:
        return False, f"Cloud worker yielding to active local execution lease holder ({lease_holder})."

    if for_live_broker:
        # Cloud Railway worker must NEVER independently submit live broker orders
        if os.getenv('RAILWAY_ENVIRONMENT') or os.getenv('RAILWAY_SERVICE_NAME') or os.getenv('CLOUD_WORKER_DISABLE_LIVE') == '1':
            return False, (
                "Cloud Railway worker is not permitted to submit live broker orders. "
                "Start the Local Execution Agent to execute live strategies."
            )
        dev_records = list(db.scalars(select(Record).where(Record.kind == 'execution_device')))
        for r in dev_records:
            try:
                d = json.loads(r.payload)
                if d.get('status') != 'REVOKED':
                    return False, (
                        "Cloud worker cannot submit live broker orders while a local execution device is registered."
                    )
            except Exception:
                continue

    return True, 'cloud-worker'


def _execute_kite_market_order(
    adapter,
    cfg: StrategyInput,
    tradingsymbol: str,
    tx_side: str,
    quantity: int,
    session_id: str,
    fallback_price: Decimal,
    existing_order_id: str | None = None,
    order_tag: str | None = None,
    db = None,
) -> tuple[str, Decimal, int, str | None, str | None]:
    """Place or sync a Zerodha order with strict status checks and cross-cycle persistence.
    Returns: (status, average_price, filled_quantity, order_id, error_message)
    status can be: 'COMPLETE', 'PARTIALLY_FILLED', 'OPEN', 'REJECTED', 'CANCELLED', 'UNKNOWN'
    """
    tag = order_tag or session_id.replace('-', '')[:20]
    is_option = (
        cfg.market in {'index-options'}
        or cfg.contract_type in {'call', 'put'}
        or bool(cfg.option_type)
        or (cfg.exchange in {'NFO', 'BFO', 'MCX'} and tradingsymbol.endswith(('CE', 'PE')))
    )

    order_id = existing_order_id
    if not order_id:
        # Idempotency / Reconciliation check before placing:
        matched = _find_broker_order_by_tag(adapter, tag)
        if matched and matched.get('order_id'):
            order_id = str(matched['order_id'])
            log.info(f"Reconciled existing order {order_id} matching tag {tag}")

    if not order_id:
        # Check single-device execution lease ownership IMMEDIATELY before submission
        ok_owner, owner_reason = _verify_execution_ownership(db, for_live_broker=True)
        if not ok_owner:
            raise PermissionError(owner_reason)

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

        try:
            resp = adapter.place_order(**order_params)
            order_id = str(resp.get('order_id') if isinstance(resp, dict) else resp or '')
        except (BrokerTransportAmbiguous, Exception) as e:
            # Reconcile: check if order reached Zerodha despite network drop / timeout
            matched = _find_broker_order_by_tag(adapter, tag)
            if matched and matched.get('order_id'):
                order_id = str(matched['order_id'])
                log.info(f"Recovered order {order_id} matching tag {tag} after transport error: {e}")
            else:
                raise

    if not order_id:
        return 'REJECTED', fallback_price, 0, None, 'Broker did not return an order_id'

    # Fast polling loop: check up to 3 times (0.15s each = ~0.45s) for immediate execution
    latest = None
    for _ in range(3):
        latest = _sync_broker_order(adapter, order_id, fallback_price)
        st = latest['status']
        if st in {'COMPLETE', 'REJECTED', 'CANCELLED'}:
            break
        time.sleep(0.15)

    if not latest:
        latest = _sync_broker_order(adapter, order_id, fallback_price)

    st = latest['status']
    filled_qty = latest['filled_quantity']
    avg_price = latest['average_price'] if latest['average_price'] > 0 else fallback_price
    msg = latest['status_message']

    if st == 'COMPLETE':
        return 'COMPLETE', avg_price, filled_qty or quantity, order_id, None
    elif st == 'REJECTED':
        return 'REJECTED', avg_price, filled_qty, order_id, msg or 'Broker rejected order'
    elif st == 'CANCELLED':
        return 'CANCELLED', avg_price, filled_qty, order_id, msg or 'Broker cancelled order'
    elif st in {'OPEN', 'PUT ORDER REQ RECEIVED', 'TRIGGER PENDING', 'VALIDATION PENDING'}:
        if filled_qty > 0:
            return 'PARTIALLY_FILLED', avg_price, filled_qty, order_id, None
        return 'OPEN', avg_price, 0, order_id, None
    else:
        # Status could not be confirmed in this tick; keep order_id for cross-cycle tracking
        if filled_qty > 0:
            return 'PARTIALLY_FILLED', avg_price, filled_qty, order_id, None
        return 'OPEN', avg_price, 0, order_id, None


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
    try:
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
            require_broker_feed=(cfg.mode == 'live'),
        )
    except TypeError:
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

    # In live mode, verify source is strictly from Zerodha Kite (never synthetic, fallback, or unverified)
    if cfg.mode == 'live':
        source = str(snap.get('source') or '')
        source_status = str(snap.get('source_status') or '')
        if (
            not source.startswith('ZERODHA_KITE')
            or snap.get('is_synthetic')
            or source_status in {'SYNTHETIC', 'UNAVAILABLE', 'PUBLIC REFERENCE', 'MIXED / FALLBACK'}
        ):
            d['feed_warning'] = 'UNVERIFIED_PRICE_SOURCE_REJECTED'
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

    account = _get_account_status(db, s.user_id)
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
        if quantity == 0 and int(d.get('entered', 0)) == 0:
            d['entry_cancelled'] = True
        d['protective_action'] = action
        move(db, s, 'EXITING')
        alert(db, s, action, {'symbol': resolved_tsym, 'net': str(net)})

    if s.state == 'ACTIVE' and clock >= cfg.stop_entry_at and d.get('entered', 0) == 0:
        d['entry_cancelled'] = True
        d['protective_action'] = d.get('protective_action') or 'ENTRY_WINDOW_EXPIRED'
        move(db, s, 'ENTRY_PAUSED')

    # Entry evaluation when waiting for signal or continuing an active entry order
    active_entry = d.get('active_entry_order')
    has_active_entry = bool(active_entry and active_entry.get('order_id'))

    if s.state == 'ACTIVE' and not d.get('entry_cancelled') and (d.get('entered', 0) == 0 or has_active_entry):
        if not has_active_entry:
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

        should_enter = has_active_entry or _condition_triggered(
            cfg, price, snap.get('st_direction'), snap.get('bars'), clock, snap.get('volume')
        )
        if should_enter:
            if cfg.mode == 'live':
                if not kite_adapter or not cfg.confirm_live:
                    d['entry_cancelled'] = True
                    d['protective_action'] = 'BROKER_DISCONNECTED'
                    move(db, s, 'ENTRY_PAUSED')
                    alert(db, s, 'BROKER_DISCONNECTED')
                    s.data = json.dumps(d)
                    return
                entry_tag = active_entry.get('tag') if active_entry else f"{s.id.replace('-', '')[:15]}E"
                existing_oid = active_entry.get('order_id') if active_entry else None
                try:
                    st, execution, filled_qty, order_id, err_msg = _execute_kite_market_order(
                        kite_adapter, cfg, resolved_tsym, cfg.side, cfg.quantity, s.id, price, existing_order_id=existing_oid, order_tag=entry_tag, db=db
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
                    d.pop('active_entry_order', None)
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

                if st == 'COMPLETE':
                    filled = filled_qty or cfg.quantity
                    prior_filled = int(d.get('entered', 0))
                    delta_qty = filled - prior_filled
                    d['entered'] = filled
                    d['quantity'] = filled
                    d['entry_price'] = str(execution)
                    d['entry_cost'] = str(execution * Decimal(filled))
                    d['entry_time'] = d.get('entry_time') or clock.isoformat()
                    if prior_filled == 0:
                        d['fees'] = str(Decimal(d['fees']) + cfg.fees_per_fill)
                    d['broker_order_id'] = order_id
                    d.pop('active_entry_order', None)
                    if delta_qty > 0:
                        record(
                            db,
                            s,
                            'trade',
                            {
                                'side': cfg.side,
                                'tradingsymbol': resolved_tsym,
                                'quantity': delta_qty,
                                'price': str(execution),
                                'fees': str(cfg.fees_per_fill if prior_filled == 0 else '0'),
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
                            'filled': filled,
                            'quantity': cfg.quantity,
                            'price': str(execution),
                            'order_id': order_id,
                            'mode': cfg.mode,
                        },
                    )
                    alert(db, s, f'ENTRY_FILLED:{cfg.side}', {'symbol': resolved_tsym, 'price': str(execution), 'mode': cfg.mode})
                    if cfg.mode == 'live' and kite_adapter and filled > 0:
                        tick = Decimal('0.05')
                        target_move = ((cfg.target / Decimal(filled)) / tick).quantize(Decimal('1')) * tick
                        loss_move = ((cfg.max_loss / Decimal(filled)) / tick).quantize(Decimal('1')) * tick
                        target_move = max(tick, target_move)
                        loss_move = max(tick, loss_move)
                        if cfg.side == 'BUY':
                            target_px = float(execution + target_move)
                            stop_px = float(max(tick, execution - loss_move))
                        else:
                            target_px = float(max(tick, execution - target_move))
                            stop_px = float(execution + loss_move)
                        gtt_id = place_safety_gtt(
                            kite_adapter=kite_adapter,
                            tradingsymbol=resolved_tsym,
                            exchange=snap.get('exchange', 'NSE'),
                            last_price=float(execution),
                            quantity=filled,
                            target_price=target_px,
                            stoploss_price=stop_px,
                            side=cfg.side,
                            product=cfg.product or 'NRML',
                        )
                        if gtt_id:
                            d['gtt_trigger_id'] = gtt_id
                            record(db, s, 'notification', {'event': 'SAFETY_GTT_PLACED', 'trigger_id': gtt_id})
                        else:
                            d['gtt_supported'] = is_gtt_eligible(snap.get('exchange', 'NSE'), cfg.product or '')
                elif st == 'PARTIALLY_FILLED':
                    filled = filled_qty
                    prior_filled = int(d.get('entered', 0))
                    delta_qty = filled - prior_filled
                    d['entered'] = filled
                    d['quantity'] = filled
                    d['entry_price'] = str(execution)
                    d['entry_cost'] = str(execution * Decimal(filled))
                    d['entry_time'] = d.get('entry_time') or clock.isoformat()
                    if prior_filled == 0:
                        d['fees'] = str(Decimal(d['fees']) + cfg.fees_per_fill)
                    d['broker_order_id'] = order_id
                    d['active_entry_order'] = {
                        'order_id': order_id,
                        'tag': entry_tag,
                        'filled_quantity': filled,
                        'requested_quantity': cfg.quantity,
                        'last_sync': clock.isoformat(),
                    }
                    if delta_qty > 0:
                        record(
                            db,
                            s,
                            'trade',
                            {
                                'side': cfg.side,
                                'tradingsymbol': resolved_tsym,
                                'quantity': delta_qty,
                                'price': str(execution),
                                'fees': str(cfg.fees_per_fill if prior_filled == 0 else '0'),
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
                            'state': 'PARTIALLY_FILLED',
                            'filled': filled,
                            'residual': cfg.quantity - filled,
                            'quantity': cfg.quantity,
                            'price': str(execution),
                            'order_id': order_id,
                            'mode': cfg.mode,
                        },
                    )
                    alert(db, s, f'ENTRY_PARTIAL:{cfg.side}', {'symbol': resolved_tsym, 'filled': filled, 'total': cfg.quantity})
                elif st == 'OPEN':
                    if not active_entry:
                        d['active_entry_order'] = {
                            'order_id': order_id,
                            'tag': entry_tag,
                            'filled_quantity': 0,
                            'requested_quantity': cfg.quantity,
                            'placed_at': clock.isoformat(),
                        }
                        record(
                            db,
                            s,
                            'order',
                            {
                                'side': cfg.side,
                                'tradingsymbol': resolved_tsym,
                                'state': 'OPEN',
                                'filled': 0,
                                'quantity': cfg.quantity,
                                'price': str(execution),
                                'order_id': order_id,
                                'mode': cfg.mode,
                            },
                        )
                elif st in {'REJECTED', 'CANCELLED'}:
                    if int(d.get('entered', 0)) > 0:
                        d.pop('active_entry_order', None)
                        record(
                            db,
                            s,
                            'order',
                            {
                                'side': cfg.side,
                                'tradingsymbol': resolved_tsym,
                                'state': st,
                                'reason': err_msg or f'Order {st}',
                                'order_id': order_id,
                                'mode': cfg.mode,
                            },
                        )
                    else:
                        d['entry_cancelled'] = True
                        d['protective_action'] = err_msg or f'ORDER_{st}'
                        d.pop('active_entry_order', None)
                        move(db, s, 'ENTRY_PAUSED')
                        record(
                            db,
                            s,
                            'order',
                            {
                                'side': cfg.side,
                                'tradingsymbol': resolved_tsym,
                                'state': st,
                                'reason': err_msg or f'Order {st}',
                                'order_id': order_id,
                                'mode': cfg.mode,
                            },
                        )
                        alert(db, s, f'ORDER_{st}', {'reason': err_msg or f'Order {st}'})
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

        # Cancel any pending entry order if one remains and sync final filled qty
        if d.get('active_entry_order'):
            active_eo = d.pop('active_entry_order')
            if cfg.mode == 'live' and kite_adapter and active_eo.get('order_id'):
                try:
                    kite_adapter.cancel_order(live_confirmed=True, variety='regular', order_id=active_eo['order_id'])
                except Exception:
                    pass
                try:
                    synced = _sync_broker_order(kite_adapter, str(active_eo['order_id']), price)
                    synced_qty = int(synced.get('filled_quantity', 0) or 0)
                    prior_qty = int(d.get('quantity', 0) or 0)
                    if synced_qty > prior_qty:
                        avg_px = synced.get('average_price') or price
                        d['entered'] = synced_qty
                        d['quantity'] = synced_qty
                        d['entry_price'] = str(avg_px)
                        d['entry_cost'] = str(avg_px * Decimal(synced_qty))
                except Exception:
                    pass

        open_qty = int(d.get('quantity', 0))
        if open_qty > 0:
            exit_side = 'SELL' if cfg.side == 'BUY' else 'BUY'
            if cfg.mode == 'live':
                if not kite_adapter:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'BROKER_DISCONNECTED_ON_EXIT')
                    s.data = json.dumps(d)
                    return
                if d.get('gtt_trigger_id') and kite_adapter:
                    gtt_res, gen_oid = cancel_or_reconcile_safety_gtt(kite_adapter, int(d['gtt_trigger_id']))
                    record(db, s, 'notification', {'event': f'SAFETY_GTT_{gtt_res}', 'trigger_id': d['gtt_trigger_id'], 'generated_order_id': gen_oid})
                    d.pop('gtt_trigger_id', None)
                    if gtt_res == 'TRIGGERED':
                        if gen_oid:
                            # Broker GTT has already triggered! Adopt generated order to prevent dual competing exit orders!
                            if not d.get('active_exit_order'):
                                d['active_exit_order'] = {
                                    'order_id': gen_oid,
                                    'tag': f"GTT-{gen_oid}",
                                    'filled_quantity': 0,
                                    'requested_quantity': open_qty,
                                    'placed_at': clock.isoformat(),
                                }
                        else:
                            move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                            d['protective_action'] = 'GTT_TRIGGERED_ORDER_ID_MISSING'
                            alert(db, s, 'GTT_TRIGGERED_ORDER_ID_MISSING')
                            s.data = json.dumps(d)
                            return
                active_xo = d.get('active_exit_order')
                exit_tag = active_xo.get('tag') if active_xo else f"{s.id.replace('-', '')[:15]}X"
                existing_xoid = active_xo.get('order_id') if active_xo else None
                try:
                    st, exec_exit, exit_filled_qty, exit_oid, err_msg = _execute_kite_market_order(
                        kite_adapter, cfg, resolved_tsym, exit_side, open_qty, s.id, price, existing_order_id=existing_xoid, order_tag=exit_tag, db=db
                    )
                except BrokerTransportAmbiguous as e:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'AMBIGUOUS_EXIT_NO_RETRY', {'error': str(e)})
                    s.data = json.dumps(d)
                    return
                except BrokerError as e:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    d['protective_action'] = f'EXIT_REJECTED: {e}'
                    d.pop('active_exit_order', None)
                    record(db, s, 'order', {'state': 'REJECTED', 'side': exit_side, 'tradingsymbol': resolved_tsym, 'reason': str(e), 'mode': 'live'})
                    alert(db, s, 'EXIT_ORDER_REJECTED', {'reason': str(e)})
                    s.data = json.dumps(d)
                    return
                except Exception as e:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    alert(db, s, 'AMBIGUOUS_EXIT_NO_RETRY', {'error': str(e)})
                    s.data = json.dumps(d)
                    return

                if st == 'COMPLETE':
                    filled = exit_filled_qty or open_qty
                    avg_in = Decimal(d['entry_cost']) / Decimal(open_qty) if open_qty else Decimal('0')
                    pnl_step = (exec_exit - avg_in) * Decimal(filled) if cfg.side == 'BUY' else (avg_in - exec_exit) * Decimal(filled)
                    d['quantity'] = 0
                    d['entry_cost'] = '0'
                    d['exit_price'] = str(exec_exit)
                    d['closed_at'] = clock.isoformat()
                    d['realized'] = str(Decimal(d['realized']) + pnl_step)
                    d['fees'] = str(Decimal(d['fees']) + cfg.fees_per_fill)
                    d.pop('active_exit_order', None)
                    record(
                        db,
                        s,
                        'trade',
                        {
                            'side': exit_side,
                            'tradingsymbol': resolved_tsym,
                            'quantity': filled,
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
                            'filled': filled,
                            'residual': 0,
                            'price': str(exec_exit),
                            'order_id': exit_oid,
                            'mode': cfg.mode,
                        },
                    )
                elif st == 'PARTIALLY_FILLED':
                    filled = exit_filled_qty
                    prior_exit_filled = active_xo.get('filled_quantity', 0) if active_xo else 0
                    delta_qty = filled - prior_exit_filled
                    if delta_qty > 0:
                        avg_in = Decimal(d['entry_cost']) / Decimal(open_qty) if open_qty else Decimal('0')
                        pnl_step = (exec_exit - avg_in) * Decimal(delta_qty) if cfg.side == 'BUY' else (avg_in - exec_exit) * Decimal(delta_qty)
                        d['quantity'] = open_qty - delta_qty
                        d['entry_cost'] = str(avg_in * Decimal(d['quantity']))
                        d['realized'] = str(Decimal(d['realized']) + pnl_step)
                        record(
                            db,
                            s,
                            'trade',
                            {
                                'side': exit_side,
                                'tradingsymbol': resolved_tsym,
                                'quantity': delta_qty,
                                'price': str(exec_exit),
                                'fees': '0',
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
                                'state': 'PARTIALLY_FILLED',
                                'filled': filled,
                                'residual': open_qty - delta_qty,
                                'price': str(exec_exit),
                                'order_id': exit_oid,
                                'mode': cfg.mode,
                            },
                        )
                    d['active_exit_order'] = {
                        'order_id': exit_oid,
                        'tag': exit_tag,
                        'filled_quantity': filled,
                        'requested_quantity': open_qty,
                        'last_sync': clock.isoformat(),
                    }
                    s.data = json.dumps(d)
                    return
                elif st == 'OPEN':
                    if not active_xo:
                        d['active_exit_order'] = {
                            'order_id': exit_oid,
                            'tag': exit_tag,
                            'filled_quantity': 0,
                            'requested_quantity': open_qty,
                            'placed_at': clock.isoformat(),
                        }
                        record(
                            db,
                            s,
                            'order',
                            {
                                'side': exit_side,
                                'tradingsymbol': resolved_tsym,
                                'state': 'OPEN',
                                'filled': 0,
                                'quantity': open_qty,
                                'price': str(exec_exit),
                                'order_id': exit_oid,
                                'mode': cfg.mode,
                            },
                        )
                    s.data = json.dumps(d)
                    return
                elif st in {'REJECTED', 'CANCELLED'}:
                    move(db, s, 'MANUAL_INTERVENTION_REQUIRED')
                    d['protective_action'] = f'EXIT_{st}: {err_msg}'
                    d.pop('active_exit_order', None)
                    record(
                        db,
                        s,
                        'order',
                        {
                            'side': exit_side,
                            'tradingsymbol': resolved_tsym,
                            'state': st,
                            'reason': err_msg or f'Exit {st}',
                            'order_id': exit_oid,
                            'mode': cfg.mode,
                        },
                    )
                    alert(db, s, f'EXIT_ORDER_{st}', {'reason': err_msg or f'Exit {st}'})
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
            if int(d.get('entered', 0)) == 0:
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

        # Enforce distributed lease fencing across both local agents and cloud worker
        ok_owner, owner_reason = _verify_execution_ownership(db, for_live_broker=False)
        if not ok_owner:
            log.warning(f"Execution fenced out: {owner_reason}")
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
            d_check = json.loads(s.data or '{}')
            if d_check.get('explicitly_authorized') is False:
                continue
            cfg_check = json.loads(s.snapshot or '{}')
            if cfg_check.get('mode') == 'live' and s.state == 'DRAFT' and not d_check.get('explicitly_authorized'):
                has_start_cmd = db.scalar(select(Command).where(Command.session_id == s.id, Command.kind == 'START'))
                if not has_start_cmd:
                    d_check['entry_cancelled'] = True
                    d_check['protective_action'] = 'UNAUTHORIZED_LIVE_SESSION'
                    s.data = json.dumps(d_check)
                    move(db, s, 'STOPPED')
                    continue
            if recover and s.state in {'ACTIVE', 'ENTRY_PAUSED', 'EXITING', 'RECONCILING', 'STARTING'}:
                if cfg_check.get('mode') == 'live' and not d_check.get('explicitly_authorized'):
                    d_check['entry_cancelled'] = True
                    d_check['protective_action'] = 'UNAUTHORIZED_RECOVERY_BLOCKED'
                    s.data = json.dumps(d_check)
                    move(db, s, 'ENTRY_PAUSED')
                    continue
                if s.state != 'RECONCILING':
                    move(db, s, 'RECONCILING')
                d = json.loads(s.data or '{}')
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
