"""Fundamental daily account-level guardrails, risk limits, and paper execution controls."""
import json
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, field_validator, model_validator
from sqlalchemy import select
from .schemas import Strict
from .domain import money, account_daily_pnl
from .db import Record, TradingSession, get_db
from .auth import current_user, writer, audit

router = APIRouter(prefix='/api/fundamental', tags=['Fundamental'])

IST = ZoneInfo('Asia/Kolkata')
TERMINAL = {'COMPLETED', 'STOPPED', 'FAILED', 'MANUAL_INTERVENTION_REQUIRED'}


class Fundamental(Strict):
    active: bool = False
    open_time: str = Field(default='09:00', pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    close_time: str = Field(default='23:15', pattern=r'^([01][0-9]|2[0-3]):[0-5][0-9]$')
    daily_target: Decimal = Field(default=Decimal('1000'), gt=0, le=100000000, decimal_places=2)
    daily_loss: Decimal = Field(default=Decimal('1000'), gt=0, le=100000000, decimal_places=2)
    volume_enabled: bool = False
    minimum_volume: int = Field(default=100000, ge=1, le=1000000000, strict=True)
    ma_enabled: bool = False
    ma_period: int = Field(default=10, ge=2, le=500, strict=True)
    _money = field_validator('daily_target', 'daily_loss', mode='before')(money)

    @model_validator(mode='after')
    def session_order(self):
        if self.open_time >= self.close_time:
            raise ValueError('Close time must be later than open time on the same IST day')
        return self


def get_ist_now(clock: datetime | None = None) -> datetime:
    if clock is None:
        clock = datetime.now(timezone.utc)
    elif clock.tzinfo is None:
        clock = clock.replace(tzinfo=timezone.utc)
    return clock.astimezone(IST)


def get_fundamental_plan(db, user_id: str) -> tuple[Fundamental, bool]:
    row = db.scalar(
        select(Record)
        .where(Record.user_id == user_id, Record.kind == 'fundamental')
        .order_by(Record.created.desc())
        .limit(1)
    )
    if not row:
        return Fundamental(), False
    try:
        data = json.loads(row.payload)
        return Fundamental.model_validate(data), True
    except Exception:
        return Fundamental(), False


def get_daily_lockout(db, user_id: str, date_str: str) -> dict | None:
    row = db.scalar(
        select(Record)
        .where(Record.user_id == user_id, Record.kind == 'fundamental_lockout')
        .order_by(Record.created.desc())
        .limit(1)
    )
    if not row:
        return None
    try:
        payload = json.loads(row.payload)
        if payload.get('date') == date_str and payload.get('active', True):
            return payload
    except Exception:
        pass
    return None


def set_daily_lockout(db, user_id: str, date_str: str, reason: str, net: Decimal, target: Decimal, loss: Decimal):
    payload = {
        'date': date_str,
        'reason': reason,
        'locked_at': datetime.now(timezone.utc).isoformat(),
        'active': True,
        'net': str(net),
        'target': str(target),
        'daily_loss': str(loss),
    }
    db.add(Record(user_id=user_id, kind='fundamental_lockout', payload=json.dumps(payload)))
    audit(db, user_id, 'DAILY_LOCKOUT_TRIGGERED', {'date': date_str, 'reason': reason, 'net': str(net)})


def clear_daily_lockout(db, user_id: str, date_str: str):
    payload = {
        'date': date_str,
        'reason': 'MANUALLY_CLEARED',
        'locked_at': datetime.now(timezone.utc).isoformat(),
        'active': False,
    }
    db.add(Record(user_id=user_id, kind='fundamental_lockout', payload=json.dumps(payload)))
    audit(db, user_id, 'DAILY_LOCKOUT_RESET_REQUESTED', {'date': date_str})


def calculate_user_daily_pnl(db, user_id: str, today_ist: str) -> dict:
    sessions = list(db.scalars(
        select(TradingSession)
        .where(TradingSession.user_id == user_id)
        .order_by(TradingSession.created.desc())
    ))
    matching_sessions_data = []
    active_count = 0
    open_positions_count = 0
    session_summaries = []

    for s in sessions:
        try:
            s_dt = datetime.fromisoformat(s.created)
            if s_dt.tzinfo is None:
                s_dt = s_dt.replace(tzinfo=timezone.utc)
            s_ist_date = s_dt.astimezone(IST).strftime('%Y-%m-%d')
        except Exception:
            s_ist_date = ''

        is_active = s.state not in TERMINAL
        is_today = (s_ist_date == today_ist)

        if is_active or is_today:
            try:
                d = json.loads(s.data)
            except Exception:
                d = {}
            matching_sessions_data.append(d)
            if is_active:
                active_count += 1
            qty = d.get('quantity', 0)
            if qty > 0:
                open_positions_count += 1
            session_summaries.append({
                'id': s.id,
                'state': s.state,
                'quantity': qty,
                'residual': qty if s.state in {'EXITING', 'RECONCILING'} else 0,
                'realized': d.get('realized', '0'),
                'unrealized': d.get('unrealized', '0'),
                'fees': d.get('fees', '0'),
                'estimated_net': d.get('estimated_net', '0'),
                'protective_action': d.get('protective_action'),
                'created': s.created
            })

    pnl_dict = account_daily_pnl(matching_sessions_data)
    return {
        'realized': str(pnl_dict['realized']),
        'unrealized': str(pnl_dict['unrealized']),
        'fees': str(pnl_dict['fees']),
        'net': str(pnl_dict['net']),
        'sessions_count': len(matching_sessions_data),
        'active_count': active_count,
        'open_positions_count': open_positions_count,
        'sessions': session_summaries
    }


@router.get('')
def read(user=Depends(current_user), db=Depends(get_db)):
    plan, saved = get_fundamental_plan(db, user.id)
    now_ist = get_ist_now()
    today_ist = now_ist.strftime('%Y-%m-%d')
    time_ist = now_ist.strftime('%H:%M')

    pnl_info = calculate_user_daily_pnl(db, user.id, today_ist)
    lockout = get_daily_lockout(db, user.id, today_ist)

    if not plan.active:
        status = 'INACTIVE'
    elif lockout:
        status = lockout['reason']
    elif time_ist >= plan.close_time:
        status = 'SQUARE_OFF'
    elif time_ist < plan.open_time:
        status = 'PRE_OPEN'
    else:
        status = 'ACTIVE'

    return {
        'config': plan.model_dump(mode='json'),
        'saved': saved,
        'active': plan.active,
        'automatic_enforcement': plan.active,
        'status': status,
        'today': today_ist,
        'ist_time': time_ist,
        'account_pnl': {
            'realized': pnl_info['realized'],
            'unrealized': pnl_info['unrealized'],
            'fees': pnl_info['fees'],
            'net': pnl_info['net']
        },
        'lockout': lockout,
        'managed_sessions': {
            'total_active': pnl_info['active_count'],
            'open_positions': pnl_info['open_positions_count'],
            'sessions': pnl_info['sessions']
        }
    }


@router.post('')
def save(body: Fundamental, user=Depends(writer), db=Depends(get_db)):
    db.add(Record(user_id=user.id, kind='fundamental', payload=body.model_dump_json()))
    audit(db, user.id, 'FUNDAMENTAL_PLAN_SAVED', {
        'active': body.active,
        'daily_target': str(body.daily_target),
        'daily_loss': str(body.daily_loss),
        'open_time': body.open_time,
        'close_time': body.close_time,
        'volume_enabled': body.volume_enabled,
        'ma_enabled': body.ma_enabled,
        'automatic_enforcement': body.active
    })
    db.commit()
    mode_text = 'ACTIVE and enforced in paper mode' if body.active else 'INACTIVE (planning only)'
    return {
        'message': f'Fundamental plan saved. Enforcement is {mode_text}.',
        'active': body.active,
        'automatic_enforcement': body.active
    }


@router.post('/toggle')
def toggle(user=Depends(writer), db=Depends(get_db)):
    plan, saved = get_fundamental_plan(db, user.id)
    new_active = not plan.active
    updated = plan.model_copy(update={'active': new_active})
    db.add(Record(user_id=user.id, kind='fundamental', payload=updated.model_dump_json()))
    audit(db, user.id, 'FUNDAMENTAL_ENFORCEMENT_TOGGLED', {'active': new_active})
    db.commit()
    mode_text = 'ACTIVE and enforced in paper mode' if new_active else 'INACTIVE (planning only)'
    return {
        'message': f'Fundamental enforcement is now {mode_text}.',
        'active': new_active,
        'automatic_enforcement': new_active
    }


@router.post('/reset-lockout')
def reset_lockout(user=Depends(writer), db=Depends(get_db)):
    now_ist = get_ist_now()
    today_ist = now_ist.strftime('%Y-%m-%d')
    clear_daily_lockout(db, user.id, today_ist)
    db.commit()
    return {'message': f'Daily lockout reset for {today_ist} IST.'}


@router.post('/exit-all')
def exit_all(user=Depends(writer), db=Depends(get_db)):
    sessions = list(db.scalars(
        select(TradingSession)
        .where(TradingSession.user_id == user.id, TradingSession.state.not_in(TERMINAL))
        .with_for_update()
    ))
    for session in sessions:
        data = json.loads(session.data)
        data['emergency'] = True
        data['entry_cancelled'] = True
        session.data = json.dumps(data)
        audit(db, user.id, 'EMERGENCY_STOP_REQUESTED', {'source': 'fundamental_exit_all'}, session.id)
    db.commit()
    return {
        'requested': len(sessions),
        'message': f'Exit requested for {len(sessions)} managed paper sessions. Monitor residual quantities until flat; no broker positions were changed.'
    }
