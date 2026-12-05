import struct
import time

import pytest

from agent.websocket_feed import KiteWebSocketFeed


@pytest.mark.parametrize('segment,raw,expected', [
    (1, 12345, 123.45), (3, 830000000, 83),
    (6, 830000, 83), (12, 1234500, 123.45),
])
def test_segment_price_scales(segment, raw, expected):
    feed = KiteWebSocketFeed('fake', 'fake')
    feed._is_connected = True
    token = 256 + segment
    feed._parse_binary_packets(struct.pack('>HHII', 1, 8, token, raw))
    assert feed.get_ltp(token) == expected
    feed._is_connected = False
    assert feed.get_ltp(token) is None


def test_exchange_timestamp_orders_and_ages_ticks():
    feed = KiteWebSocketFeed('fake', 'fake')
    feed._is_connected = True
    def packet(stamp, price):
        body = bytearray(184)
        struct.pack_into('>II', body, 0, 257, price)
        struct.pack_into('>I', body, 60, stamp)
        return struct.pack('>HH', 1, 184) + body
    now = int(time.time())
    feed._parse_binary_packets(packet(now, 10000))
    feed._parse_binary_packets(packet(now - 1, 9000))
    assert feed.get_ltp(257) == 100
    # Returned diagnostics cannot mutate the shared cache.
    feed.get_tick(257)['ltp'] = 0
    assert feed.get_ltp(257) == 100
    other = KiteWebSocketFeed('fake', 'fake')
    other._is_connected = True
    other._parse_binary_packets(packet(now - 20, 10000))
    assert other.get_ltp(257) is None


def test_malformed_packet_and_invalid_tokens_are_ignored():
    feed = KiteWebSocketFeed('fake', 'fake')
    feed.subscribe([-1, 0, 2**32, 'invalid', 257])
    assert feed._tokens == {257}
    feed._parse_binary_packets(struct.pack('>HHII', 1, 9, 257, 12345) + b'x')
    assert feed.get_tick(257) is None
