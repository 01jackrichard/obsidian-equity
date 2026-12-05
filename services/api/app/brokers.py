"""Kite Connect REST boundary with safe defaults and explicit opt-in live execution.
The official SDK is excluded because its Autobahn pin fails dependency auditing.
Protocol follows https://kite.trade/docs/connect/v3/ . No order request is blindly retried.
"""
import hashlib
import json
import threading
from decimal import Decimal
from typing import Protocol
from urllib.parse import urlencode
import httpx
from cryptography.fernet import Fernet, MultiFernet
from .config import settings


class BrokerError(RuntimeError):
    pass


class BrokerAuthenticationError(BrokerError):
    pass


class BrokerTransportAmbiguous(BrokerError):
    """Network timeout or connection drop after sending an order payload to the broker.
    The order might or might not have been accepted by the broker. Blind retries are strictly forbidden."""
    pass


class BrokerAdapter(Protocol):
    def positions(self): ...
    def orders(self): ...
    def trades(self): ...
    def place_order(self, **order): ...


class OwnedBroker:
    """Recheck ownership at every mutation, including protective GTT operations."""
    def __init__(self, adapter, assert_owner):
        self._adapter = adapter
        self._assert_owner = assert_owner

    def __getattr__(self, name):
        target = getattr(self._adapter, name)
        if name in {'place_order', 'modify_order', 'cancel_order'}:
            def mutate(*args, **kwargs):
                self._assert_owner()
                return target(*args, **kwargs)
            return mutate
        if name == '_request':
            def request(method, *args, **kwargs):
                if method.upper() in {'POST', 'PUT', 'DELETE'}:
                    self._assert_owner()
                return target(method, *args, **kwargs)
            return request
        return target


def safe_numbers(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {k: safe_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [safe_numbers(v) for v in value]
    return value


class KiteAdapter:
    BASE = 'https://api.kite.trade'

    def __init__(self, token=None, transport=None, api_key=None, api_secret=None):
        self.token = token
        self.transport = transport
        self.api_key = api_key or settings.kite_api_key
        self.api_secret = api_secret or settings.kite_api_secret
        self.client = self  # Compatibility for owner-bound authentication service.
        self._http: httpx.Client | None = None
        self._http_lock = threading.Lock()

    def _get_http_client(self) -> httpx.Client:
        with self._http_lock:
            if self._http is None or self._http.is_closed:
                self._http = httpx.Client(
                    timeout=10.0,
                    follow_redirects=False,
                    transport=self.transport,
                    limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
                )
            return self._http

    def close(self) -> None:
        with self._http_lock:
            if self._http is not None and not self._http.is_closed:
                try:
                    self._http.close()
                except Exception:
                    pass
                self._http = None

    def set_access_token(self, token):
        self.token = token

    def login_url(self):
        return 'https://kite.zerodha.com/connect/login?' + urlencode({'v': '3', 'api_key': self.api_key})

    def _request(self, method, path, data=None, params=None, authenticated=True, raw=False):
        mutates_order = method in {'POST', 'PUT', 'DELETE'} and (
            path.startswith('/orders/') or path.startswith('/gtt/triggers')
        )
        headers = {'X-Kite-Version': '3'}
        if authenticated:
            if not self.token:
                raise BrokerAuthenticationError('Broker reauthentication required')
            headers['Authorization'] = 'token ' + self.api_key + ':' + self.token
        try:
            http_client = self._get_http_client()
            response = http_client.request(method, self.BASE + path, headers=headers, data=data, params=params)
            if response.status_code in {401, 403}:
                msg = 'Broker reauthentication required'
                if response.status_code == 403:
                    try:
                        payload = json.loads(response.text)
                        if isinstance(payload, dict) and payload.get('message'):
                            msg = str(payload['message'])
                    except Exception:
                        pass
                raise BrokerAuthenticationError(msg)
            if response.status_code >= 300:
                if mutates_order and response.status_code >= 500:
                    raise BrokerTransportAmbiguous('Broker mutation response unconfirmed; reconciliation required')
                msg = f'Broker request failed ({response.status_code})'
                try:
                    payload = json.loads(response.text)
                    if isinstance(payload, dict):
                        extracted = payload.get('message') or payload.get('error_type')
                        if extracted:
                            msg = str(extracted)
                except Exception:
                    pass
                raise BrokerError(msg)
            if raw:
                return response.text
            payload = json.loads(response.text, parse_float=Decimal)
            if not isinstance(payload, dict):
                raise ValueError('Invalid broker response shape')
            if payload.get('status') != 'success' or 'data' not in payload:
                raise BrokerError(str(payload.get('message') or 'Invalid broker response'))
            result = safe_numbers(payload['data'])
            if mutates_order and path.startswith('/orders/') and (
                not isinstance(result, dict) or not result.get('order_id')
            ):
                raise BrokerTransportAmbiguous('Broker order acknowledgement missing; reconciliation required')
            return result
        except (httpx.TimeoutException, httpx.NetworkError):
            if mutates_order:
                raise BrokerTransportAmbiguous('Broker order transport timeout or network error; order state unconfirmed')
            raise BrokerError('Broker response unavailable or invalid; request was not retried') from None
        except (BrokerError, BrokerAuthenticationError):
            raise
        except (httpx.HTTPError, ValueError, TypeError):
            if mutates_order:
                raise BrokerTransportAmbiguous('Broker mutation response unavailable or invalid; reconciliation required') from None
            raise BrokerError('Broker response unavailable or invalid; request was not retried') from None

    def exchange(self, request_token):
        return self.generate_session(request_token, self.api_secret)

    def generate_session(self, request_token, api_secret):
        checksum = hashlib.sha256((self.api_key + request_token + api_secret).encode()).hexdigest()
        return self._request(
            'POST',
            '/session/token',
            data={'api_key': self.api_key, 'request_token': request_token, 'checksum': checksum},
            authenticated=False,
        )

    def invalidate_access_token(self):
        return self._request('DELETE', '/session/token', params={'api_key': self.api_key, 'access_token': self.token})

    def profile(self):
        return self._request('GET', '/user/profile')

    def funds(self):
        return self._request('GET', '/user/margins')

    def positions(self):
        return self._request('GET', '/portfolio/positions')

    def orders(self):
        return self._request('GET', '/orders')

    def order_history(self, order_id: str):
        return self._request('GET', f'/orders/{order_id}')

    def trades(self):
        return self._request('GET', '/trades')

    def holdings(self):
        return self._request('GET', '/portfolio/holdings')

    def instruments(self, exchange: str = 'NFO'):
        allowed = {'NSE', 'NFO', 'MCX', 'CDS', 'BSE', 'BFO'}
        if exchange not in allowed:
            raise ValueError('Unsupported exchange')
        return self._request('GET', f'/instruments/{exchange}', raw=True)

    def quote(self, instruments: list[str]):
        if not instruments:
            return {}
        return self._request('GET', '/quote', params=[('i', sym) for sym in instruments])

    def ltp(self, instruments: list[str]):
        if not instruments:
            return {}
        return self._request('GET', '/quote/ltp', params=[('i', sym) for sym in instruments])

    def candles(self, token, start, end, interval):
        if not str(token).isdigit() or interval not in {'minute', '3minute', '5minute', '10minute', '15minute', '30minute', '60minute', 'day'}:
            raise ValueError('Unsupported historical request')
        return self._request('GET', f'/instruments/historical/{token}/{interval}', params={'from': str(start), 'to': str(end)})

    def place_order(self, live_confirmed: bool = False, variety: str = 'regular', **order):
        if not live_confirmed:
            raise PermissionError('Live execution disabled without explicit live confirmation')
        if 'validity' not in order:
            order['validity'] = 'DAY'
        required = {'exchange', 'tradingsymbol', 'transaction_type', 'quantity', 'order_type', 'product', 'validity'}
        if not required.issubset(order.keys()):
            raise ValueError('Missing required order parameters')
        return self._request('POST', f'/orders/{variety}', data=order)

    def modify_order(self, live_confirmed: bool = False, variety: str = 'regular', order_id: str = '', **order):
        if not live_confirmed:
            raise PermissionError('Live modification disabled without explicit live confirmation')
        if not order_id:
            raise ValueError('order_id required')
        return self._request('PUT', f'/orders/{variety}/{order_id}', data=order)

    def cancel_order(self, live_confirmed: bool = False, variety: str = 'regular', order_id: str = ''):
        if not live_confirmed:
            raise PermissionError('Live cancellation disabled without explicit live confirmation')
        if not order_id:
            raise ValueError('order_id required')
        return self._request('DELETE', f'/orders/{variety}/{order_id}')


def _get_fernet() -> MultiFernet:
    if not settings.encryption_key:
        raise RuntimeError('ENCRYPTION_KEY is not configured')
    keys = [Fernet(k.strip().encode()) for k in settings.encryption_key.split(',') if k.strip()]
    if not keys:
        raise RuntimeError('ENCRYPTION_KEY is not configured')
    return MultiFernet(keys)


def encrypt(value: str) -> str:
    return _get_fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    return _get_fernet().decrypt(value.encode()).decode()
