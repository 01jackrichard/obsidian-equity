"""Safety GTT (Good-Til-Triggered) Order Management for Zerodha Kite Connect.
Deploys broker-side OCO (target + stoploss) triggers for supported equity and F&O segments,
strictly excludes unsupported segments (CDS, BCD) and unsupported products (MIS, BO, CO),
and safely reconciles GTT trigger-vs-cancel race conditions to prevent competing exit orders.
"""
import json
import logging
from typing import Optional, Dict, Any, Tuple

log = logging.getLogger('hermes.gtt')

# Exchanges supported by Zerodha GTT
SUPPORTED_GTT_EXCHANGES = {'NSE', 'BSE', 'NFO', 'BFO', 'MCX'}
UNSUPPORTED_GTT_EXCHANGES = {'CDS', 'BCD'}

# Zerodha GTT orders ONLY permit Delivery (CNC) or Normal (NRML) (and MTF for equity delivery).
# Intraday (MIS), Bracket (BO), and Cover (CO) orders are explicitly disallowed by Zerodha.
SUPPORTED_GTT_PRODUCTS = {'CNC', 'NRML', 'MTF'}
UNSUPPORTED_GTT_PRODUCTS = {'MIS', 'BO', 'CO'}


def describe_gtt_support(exchange: str, product: str) -> Tuple[bool, str]:
    """Return (supported, reason) for Zerodha GTT eligibility."""
    ex = (exchange or '').upper().strip()
    prod = (product or '').upper().strip()
    if ex in UNSUPPORTED_GTT_EXCHANGES:
        return False, f'Exchange {ex} does not support Zerodha GTT; using software stop-loss monitoring only.'
    if ex not in SUPPORTED_GTT_EXCHANGES:
        return False, f'Exchange {ex or "UNKNOWN"} is not in Zerodha GTT-supported exchanges; using software stop-loss only.'
    if prod in UNSUPPORTED_GTT_PRODUCTS:
        return False, f'Product {prod} (intraday/bracket) does not support Zerodha GTT; using software stop-loss monitoring only.'
    if prod not in SUPPORTED_GTT_PRODUCTS and prod != '':
        return False, f'Product {prod} is not eligible for Zerodha GTT; using software stop-loss monitoring only.'
    return True, f'Broker-side GTT OCO eligible for {ex}/{prod or "NRML"}.'


def is_gtt_supported(exchange: str) -> bool:
    """Returns True if Zerodha supports GTT triggers for the given exchange."""
    ex = (exchange or '').upper().strip()
    if ex in UNSUPPORTED_GTT_EXCHANGES:
        return False
    return ex in SUPPORTED_GTT_EXCHANGES


def is_gtt_eligible(exchange: str, product: str) -> bool:
    """Validates both exchange segment and product type for Zerodha GTT eligibility.
    Zerodha rejects GTT for Currency (CDS/BCD) and Intraday products (MIS/BO/CO).
    """
    ex = (exchange or '').upper().strip()
    prod = (product or '').upper().strip()
    if not is_gtt_supported(ex):
        return False
    if prod in UNSUPPORTED_GTT_PRODUCTS:
        return False
    return prod in SUPPORTED_GTT_PRODUCTS or prod == ''


def get_gtt_trigger(kite_adapter, trigger_id: int) -> Optional[Dict[str, Any]]:
    """Fetches details of an existing GTT trigger from Zerodha."""
    if not trigger_id or not kite_adapter or not hasattr(kite_adapter, '_request'):
        return None
    try:
        res = kite_adapter._request('GET', f'/gtt/triggers/{trigger_id}')
        if isinstance(res, dict) and 'status' in res and 'condition' in res:
            return res
        elif isinstance(res, dict) and 'data' in res:
            return res['data']
        return res if isinstance(res, dict) else None
    except Exception as e:
        log.warning(f"Failed to query GTT trigger #{trigger_id}: {e}")
        return None


def place_safety_gtt(
    kite_adapter,
    tradingsymbol: str,
    exchange: str,
    last_price: float,
    quantity: int,
    target_price: float,
    stoploss_price: float,
    side: str = 'BUY',
    product: str = 'NRML',
) -> Optional[int]:
    """Places a broker-side OCO safety trigger on Zerodha matching engine.
    Returns trigger_id on success, or None if segment/product is unsupported or placement fails.
    """
    ex = (exchange or '').upper().strip()
    prod = (product or '').upper().strip()

    if not is_gtt_eligible(ex, prod):
        log.info(
            f"Zerodha GTT is NOT eligible for exchange '{ex}' with product '{prod}'. "
            f"(GTT requires CNC/NRML and non-CDS exchange). Relying on local trailing monitoring."
        )
        return None

    if not kite_adapter or not hasattr(kite_adapter, '_request'):
        return None

    # For a BUY position, exit is SELL. For a SELL position, exit is BUY.
    exit_type = 'SELL' if side.upper() == 'BUY' else 'BUY'

    # Zerodha GTT requires trigger_values to be strictly positive, distinct, and sorted ascending.
    stop_val = max(0.05, round(stoploss_price, 2))
    target_val = max(0.05, round(target_price, 2))
    if stop_val == target_val:
        if side.upper() == 'BUY':
            target_val = round(stop_val + 0.05, 2)
        else:
            stop_val = round(target_val + 0.05, 2)
    legs = sorted(
        [
            (
                stop_val,
                {
                    'transaction_type': exit_type,
                    'quantity': quantity,
                    'order_type': 'LIMIT',
                    'product': prod,
                    'price': stop_val,
                },
            ),
            (
                target_val,
                {
                    'transaction_type': exit_type,
                    'quantity': quantity,
                    'order_type': 'LIMIT',
                    'product': prod,
                    'price': target_val,
                },
            ),
        ],
        key=lambda item: item[0],
    )

    condition = {
        'exchange': ex,
        'tradingsymbol': tradingsymbol,
        'trigger_values': [legs[0][0], legs[1][0]],
        'last_price': max(0.05, round(last_price, 2)),
    }

    orders = [legs[0][1], legs[1][1]]

    payload = {
        'type': 'two-leg',
        'condition': json.dumps(condition),
        'orders': json.dumps(orders),
    }

    try:
        res = kite_adapter._request('POST', '/gtt/triggers', data=payload)
        trigger_id = res.get('trigger_id') if isinstance(res, dict) else None
        if trigger_id:
            log.info(f"Deployed broker-side safety GTT trigger #{trigger_id} for {tradingsymbol} ({ex})")
            return int(trigger_id)
    except Exception as e:
        log.warning(f"Could not deploy safety GTT trigger for {tradingsymbol}: {e}")

    return None


def cancel_safety_gtt(kite_adapter, trigger_id: int) -> bool:
    """Cancels an active broker-side GTT trigger."""
    if not trigger_id or not kite_adapter or not hasattr(kite_adapter, '_request'):
        return False

    try:
        kite_adapter._request('DELETE', f'/gtt/triggers/{trigger_id}')
        log.info(f"Cancelled broker-side GTT trigger #{trigger_id}")
        return True
    except Exception as e:
        log.warning(f"Failed to cancel GTT trigger #{trigger_id}: {e}")
        return False


def cancel_or_reconcile_safety_gtt(kite_adapter, trigger_id: int) -> Tuple[str, Optional[str]]:
    """Safely cancels a GTT trigger or detects if it has already triggered,
    preventing dual competing exit orders.
    
    Returns:
        (action, broker_order_id)
        - ('CANCELLED', None): Successfully cancelled on broker; safe to place market exit order.
        - ('TRIGGERED', order_id): GTT already fired! Adopt the broker-generated order; DO NOT place a second exit order!
        - ('INACTIVE', None): Trigger already expired, rejected, or cancelled.
        - ('UNKNOWN', None): Cancellation outcome unresolved; do not submit a competing exit.
    """
    if not trigger_id or not kite_adapter:
        return 'INACTIVE', None

    # 1. Inspect trigger state on Zerodha
    gtt_info = get_gtt_trigger(kite_adapter, trigger_id)
    if gtt_info:
        status = str(gtt_info.get('status') or '').lower()
        if status == 'triggered':
            # Extract generated order_id from GTT trigger payload
            gen_oid = _extract_order_id_from_gtt(gtt_info)
            log.warning(f"GTT #{trigger_id} has ALREADY TRIGGERED on Zerodha (generated order {gen_oid}). Adopting generated order.")
            return 'TRIGGERED', gen_oid
        elif status in {'cancelled', 'expired', 'rejected', 'disabled'}:
            log.info(f"GTT #{trigger_id} is inactive ({status}).")
            return 'INACTIVE', None

    # 2. Trigger is active; attempt cancellation
    cancelled = cancel_safety_gtt(kite_adapter, trigger_id)
    # Re-check even after a successful DELETE: the trigger may have fired first.
    gtt_recheck = get_gtt_trigger(kite_adapter, trigger_id)
    if gtt_recheck and str(gtt_recheck.get('status') or '').lower() == 'triggered':
        gen_oid = _extract_order_id_from_gtt(gtt_recheck)
        log.warning(f"GTT #{trigger_id} triggered during cancellation race (generated order {gen_oid}). Adopting generated order.")
        return 'TRIGGERED', gen_oid

    if gtt_recheck and str(gtt_recheck.get('status') or '').lower() in {'cancelled', 'deleted', 'expired', 'rejected', 'disabled'}:
        return 'CANCELLED' if cancelled else 'INACTIVE', None
    return 'UNKNOWN', None


def _extract_order_id_from_gtt(gtt_info: dict) -> Optional[str]:
    """Extracts the exchange order_id produced when a Zerodha GTT fires."""
    orders = gtt_info.get('orders') or []
    if isinstance(orders, str):
        try:
            orders = json.loads(orders)
        except Exception:
            orders = []

    for o in orders:
        if isinstance(o, dict):
            res = o.get('result') or {}
            ores = res.get('order_result') or {}
            if ores.get('order_id'):
                return str(ores['order_id'])
            if o.get('order_id'):
                return str(o['order_id'])
    return None
