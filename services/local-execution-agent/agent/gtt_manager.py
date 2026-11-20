"""Safe Zerodha Kite Connect GTT (Good-Til-Triggered) order manager."""
import logging
from typing import Dict, Any, Optional, List
import httpx

log = logging.getLogger('execution_agent.gtt')

# Exchanges/segments supported by Zerodha GTT
SUPPORTED_GTT_EXCHANGES = {'NSE', 'BSE', 'NFO', 'MCX'}
UNSUPPORTED_GTT_EXCHANGES = {'CDS', 'BCD'}  # Currency derivatives NOT supported by Zerodha GTT


class GTTOrderManager:
    """Manages broker-side safety GTT triggers with segment validation."""

    KITE_API_BASE = "https://api.kite.trade"

    def __init__(self, api_key: str, access_token: str):
        self.api_key = api_key
        self.access_token = access_token
        self.timeout = 7.0

    def _headers(self) -> Dict[str, str]:
        return {
            'X-Kite-Version': '3',
            'Authorization': f'token {self.api_key}:{self.access_token}',
            'Content-Type': 'application/x-www-form-urlencoded',
        }

    def is_segment_supported(self, exchange: str) -> bool:
        """Returns True if Zerodha supports GTT orders for the given exchange."""
        ex = (exchange or '').upper().strip()
        if ex in UNSUPPORTED_GTT_EXCHANGES:
            log.info(f"Exchange {ex} is currency derivatives; Zerodha GTT is NOT supported for this segment.")
            return False
        return ex in SUPPORTED_GTT_EXCHANGES

    def place_oco_gtt(
        self,
        tradingsymbol: str,
        exchange: str,
        last_price: float,
        quantity: int,
        target_trigger: float,
        target_price: float,
        stoploss_trigger: float,
        stoploss_price: float,
        transaction_type: str = 'SELL',
        product: str = 'MIS',
    ) -> Dict[str, Any]:
        """Places a two-leg OCO (target + stoploss) GTT order on Zerodha."""
        ex = (exchange or '').upper().strip()
        if not self.is_segment_supported(ex):
            raise ValueError(f"Zerodha GTT is not supported for exchange {ex} (Currency derivatives). Must use local monitoring.")

        url = f"{self.KITE_API_BASE}/gtt/triggers"

        # Construct Kite two-leg OCO payload
        # leg 1: stoploss, leg 2: target
        condition = {
            'exchange': ex,
            'tradingsymbol': tradingsymbol,
            'trigger_values': [round(stoploss_trigger, 2), round(target_trigger, 2)],
            'last_price': round(last_price, 2),
        }

        orders = [
            {
                'transaction_type': transaction_type,
                'quantity': quantity,
                'order_type': 'LIMIT',
                'product': product,
                'price': round(stoploss_price, 2),
            },
            {
                'transaction_type': transaction_type,
                'quantity': quantity,
                'order_type': 'LIMIT',
                'product': product,
                'price': round(target_price, 2),
            },
        ]

        import json
        payload = {
            'type': 'two-leg',
            'condition': json.dumps(condition),
            'orders': json.dumps(orders),
        }

        with httpx.Client(timeout=self.timeout) as client:
            res = client.post(url, data=payload, headers=self._headers())
            if res.status_code == 200:
                data = res.json().get('data', {})
                trigger_id = data.get('trigger_id')
                log.info(f"Placed OCO GTT trigger #{trigger_id} for {tradingsymbol} ({ex})")
                return data
            raise RuntimeError(f"GTT creation failed ({res.status_code}): {res.text}")

    def cancel_gtt(self, trigger_id: int) -> bool:
        """Cancels an active GTT trigger on Zerodha to prevent duplicate fills on manual exit."""
        if not trigger_id:
            return False
            
        url = f"{self.KITE_API_BASE}/gtt/triggers/{trigger_id}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                res = client.delete(url, headers=self._headers())
                if res.status_code == 200:
                    log.info(f"Successfully cancelled GTT trigger #{trigger_id}")
                    return True
                log.warning(f"Failed to cancel GTT trigger #{trigger_id}: {res.status_code} {res.text}")
                return False
        except Exception as e:
            log.warning(f"Exception cancelling GTT trigger #{trigger_id}: {e}")
            return False

    def get_gtt(self, trigger_id: int) -> Optional[Dict[str, Any]]:
        """Fetches the current status of a GTT trigger from Zerodha."""
        url = f"{self.KITE_API_BASE}/gtt/triggers/{trigger_id}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                res = client.get(url, headers=self._headers())
                if res.status_code == 200:
                    return res.json().get('data')
                return None
        except Exception as e:
            log.warning(f"Error fetching GTT trigger #{trigger_id}: {e}")
            return None
