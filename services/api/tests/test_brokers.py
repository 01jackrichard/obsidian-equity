import hashlib,json
import httpx,pytest
from app.brokers import KiteAdapter,BrokerError,BrokerAuthenticationError
from app.config import settings

def test_exchange_checksum_and_no_auth_leak(monkeypatch):
    monkeypatch.setattr(settings,'kite_api_key','testkey');monkeypatch.setattr(settings,'kite_api_secret','testsecret')
    seen=[]
    def handler(request):
        seen.append(request)
        assert 'authorization' not in request.headers
        assert hashlib.sha256(b'testkeyrequesttestsecret').hexdigest() in request.content.decode()
        return httpx.Response(200,json={'status':'success','data':{'access_token':'fake'}})
    result=KiteAdapter(transport=httpx.MockTransport(handler)).exchange('request')
    assert result['access_token']=='fake' and len(seen)==1

def test_decimal_broker_values_preserved():
    def handler(request):return httpx.Response(200,text='{"status":"success","data":{"cash":123.45}}')
    assert KiteAdapter('fake',httpx.MockTransport(handler)).funds()['cash']=='123.45'

@pytest.mark.parametrize('code',[302,401,403,429,500])
def test_errors_no_retry(code):
    seen=[]
    def handler(request):seen.append(request);return httpx.Response(code,json={'secret':'never surface'})
    with pytest.raises(BrokerError) as error:KiteAdapter('fake',httpx.MockTransport(handler)).orders()
    assert len(seen)==1 and 'never surface' not in str(error.value)

def test_timeout_no_retry():
    seen=[]
    def handler(request):seen.append(request);raise httpx.ReadTimeout('secret token')
    with pytest.raises(BrokerError) as error:KiteAdapter('fake',httpx.MockTransport(handler)).orders()
    assert len(seen)==1 and 'secret token' not in str(error.value)

def test_live_methods_never_send_request():
    def handler(request):raise AssertionError('Unexpected network request')
    adapter=KiteAdapter('fake',httpx.MockTransport(handler))
    for method in (adapter.place_order,adapter.modify_order,adapter.cancel_order):
        with pytest.raises(PermissionError):method()

def test_broker_exact_error_message_propagated():
    def handler(request):
        return httpx.Response(400, json={'status': 'error', 'message': 'Insufficient funds for NFO contract'})
    with pytest.raises(BrokerError) as exc:
        KiteAdapter('fake', httpx.MockTransport(handler)).funds()
    assert 'Insufficient funds for NFO contract' in str(exc.value)

def test_order_timeout_raises_ambiguous():
    from app.brokers import BrokerTransportAmbiguous
    def handler(request):
        raise httpx.ReadTimeout('gateway timeout')
    adapter = KiteAdapter('fake', httpx.MockTransport(handler), api_key='test_key')
    with pytest.raises(BrokerTransportAmbiguous) as exc:
        adapter.place_order(
            live_confirmed=True,
            exchange='NSE',
            tradingsymbol='RELIANCE',
            transaction_type='BUY',
            quantity=10,
            order_type='MARKET',
            product='MIS'
        )
    assert 'unconfirmed' in str(exc.value)

def test_place_order_defaults_validity():
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={'status': 'success', 'data': {'order_id': '261119001'}})
    adapter = KiteAdapter('fake', httpx.MockTransport(handler), api_key='test_key')
    res = adapter.place_order(
        live_confirmed=True,
        exchange='NSE',
        tradingsymbol='INFY',
        transaction_type='BUY',
        quantity=1,
        product='CNC',
        order_type='MARKET',
    )
    assert res['order_id'] == '261119001'
    assert 'validity=DAY' in seen[0].content.decode()

def test_direct_broker_order_endpoint(logged, monkeypatch):
    monkeypatch.setattr(settings, 'live_trading_enabled', False)
    payload = {
        'exchange': 'NSE',
        'tradingsymbol': 'INFY',
        'transaction_type': 'BUY',
        'quantity': 1,
        'product': 'CNC',
        'order_type': 'MARKET',
        'confirm_live': True,
    }
    r = logged.post('/api/broker/order', json=payload)
    assert r.status_code == 403
    assert 'Live trading is disabled' in r.text

    monkeypatch.setattr(settings, 'live_trading_enabled', True)
    monkeypatch.setattr(settings, 'live_fo_enabled', True)
    monkeypatch.setattr(settings, 'external_user_live_trading_enabled', True)
    payload['confirm_live'] = False
    r = logged.post('/api/broker/order', json=payload)
    assert r.status_code == 400

    payload['confirm_live'] = True
    r = logged.post('/api/broker/order', json=payload)
    assert r.status_code == 409


