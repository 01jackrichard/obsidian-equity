"""Zerodha KiteTicker WebSocket feed with binary packet parsing and REST fallback."""
import json
import struct
import time
import logging
import asyncio
import threading
import random
from typing import Dict, Any, Optional, Set, List

log = logging.getLogger('execution_agent.websocket_feed')


class KiteWebSocketFeed:
    """Manages real-time streaming ticks from Zerodha KiteTicker with binary decoding."""

    WS_URL = "wss://ws.kite.trade"

    def __init__(self, api_key: str, access_token: str, on_order_update=None):
        self.api_key = api_key
        self.access_token = access_token
        self.on_order_update = on_order_update
        
        self._tokens: Set[int] = set()
        self._lock = threading.Lock()
        self._ticks: Dict[int, Dict[str, Any]] = {}
        
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._is_connected = False
        self._last_tick_time: float = 0.0

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def subscribe(self, tokens: List[int]) -> None:
        """Adds instrument tokens to subscription set."""
        with self._lock:
            for t in tokens:
                try:
                    token = int(t)
                    if 0 < token <= 0xFFFFFFFF and len(self._tokens) < 3000:
                        self._tokens.add(token)
                except (TypeError, ValueError):
                    continue

    def unsubscribe(self, tokens: List[int]) -> None:
        """Removes instrument tokens from subscription set."""
        with self._lock:
            for t in tokens:
                try:
                    self._tokens.discard(int(t))
                except (TypeError, ValueError):
                    continue

    def get_ltp(self, token: int, max_age_seconds: float = 5.0) -> Optional[float]:
        """Returns the cached Last Traded Price if newer than max_age_seconds, otherwise None."""
        try:
            tok = int(token)
        except (TypeError, ValueError):
            return None
        with self._lock:
            tick = self._ticks.get(tok)
            if not tick or not self._is_connected:
                return None
            age = time.time() - tick.get('timestamp', 0)
            exchange_time = tick.get('exchange_timestamp')
            if exchange_time and not 0 <= time.time() - exchange_time <= max_age_seconds:
                return None
            if 0 <= age <= max_age_seconds:
                return tick.get('ltp')
            return None

    def get_tick(self, token: int) -> Optional[Dict[str, Any]]:
        """Returns full cached tick dictionary."""
        try:
            tok = int(token)
        except (TypeError, ValueError):
            return None
        with self._lock:
            tick = self._ticks.get(tok)
            return dict(tick) if tick else None

    def start(self) -> None:
        """Starts WebSocket listener in a separate daemon thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_thread, name="KiteWebSocketThread", daemon=True)
        self._thread.start()
        log.info("Kite WebSocket feed thread launched")

    def stop(self) -> None:
        """Stops the WebSocket thread."""
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
            log.info("Kite WebSocket feed stopped")

    def _run_thread(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._connect_and_stream())
        finally:
            loop.close()

    async def _connect_and_stream(self) -> None:
        try:
            import websockets
        except ImportError:
            log.warning("websockets package not available; running in REST-fallback mode only")
            return

        ws_endpoint = f"{self.WS_URL}?api_key={self.api_key}&access_token={self.access_token}"
        reconnect_delay = 1.0

        while not self._stop_event.is_set():
            try:
                log.info(f"Connecting to KiteTicker WebSocket...")
                async with websockets.connect(ws_endpoint, ping_interval=10, ping_timeout=10) as ws:
                    self._is_connected = True
                    reconnect_delay = 1.0
                    log.info("KiteTicker WebSocket successfully connected")

                    # Subscribe to existing tokens
                    with self._lock:
                        tokens_to_sub = list(self._tokens)
                    if tokens_to_sub:
                        await ws.send(json.dumps({"a": "subscribe", "v": tokens_to_sub}))
                        await ws.send(json.dumps({"a": "mode", "v": ["full", tokens_to_sub]}))

                    last_tokens_snapshot = set(tokens_to_sub)

                    while not self._stop_event.is_set():
                        # Check for added or removed tokens
                        with self._lock:
                            current_tokens = set(self._tokens)
                        new_tokens = current_tokens - last_tokens_snapshot
                        removed_tokens = last_tokens_snapshot - current_tokens
                        if new_tokens:
                            sub_list = list(new_tokens)
                            await ws.send(json.dumps({"a": "subscribe", "v": sub_list}))
                            await ws.send(json.dumps({"a": "mode", "v": ["full", sub_list]}))
                        if removed_tokens:
                            unsub_list = list(removed_tokens)
                            await ws.send(json.dumps({"a": "unsubscribe", "v": unsub_list}))
                        if new_tokens or removed_tokens:
                            last_tokens_snapshot = current_tokens

                        try:
                            msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                            if isinstance(msg, bytes):
                                self._parse_binary_packets(msg)
                            elif isinstance(msg, str):
                                try:
                                    event = json.loads(msg)
                                    if isinstance(event, dict) and event.get('type') == 'order' and isinstance(event.get('data'), dict) and self.on_order_update:
                                        await asyncio.to_thread(self.on_order_update, event['data'])
                                except Exception as event_error:
                                    log.error('Order event processing failed (%s); REST reconciliation required', type(event_error).__name__)
                        except asyncio.TimeoutError:
                            continue

            except Exception as e:
                self._is_connected = False
                if self._stop_event.is_set():
                    break
                # Exception text may contain the URL with access-token query parameters.
                log.warning("KiteTicker connection failed (%s); reconnecting", type(e).__name__)
                await asyncio.sleep(random.uniform(reconnect_delay / 2, reconnect_delay))
                reconnect_delay = min(reconnect_delay * 2.0, 30.0)

        self._is_connected = False

    def _parse_binary_packets(self, data: bytes) -> None:
        """Parses Zerodha binary protocol packets."""
        if len(data) < 2:
            return

        try:
            num_packets = struct.unpack(">H", data[0:2])[0]
            offset = 2
            now = time.time()

            for _ in range(num_packets):
                if offset + 2 > len(data):
                    break
                packet_len = struct.unpack(">H", data[offset:offset+2])[0]
                offset += 2
                if offset + packet_len > len(data):
                    break
                packet_data = data[offset:offset+packet_len]
                offset += packet_len

                if packet_len in {8, 28, 32, 44, 184}:
                    token = struct.unpack(">I", packet_data[0:4])[0]
                    raw_ltp = struct.unpack(">I", packet_data[4:8])[0]
                    
                    # Segment divisors match the official pykiteconnect ticker parser.
                    segment = token & 0xFF
                    divisor = 10000000.0 if segment == 3 else 10000.0 if segment in {6, 12} else 100.0
                    ltp = raw_ltp / divisor
                    if token == 0 or ltp <= 0:
                        continue
                    exchange_timestamp = None
                    if packet_len == 32:
                        exchange_timestamp = struct.unpack('>I', packet_data[28:32])[0]
                    elif packet_len == 184:
                        exchange_timestamp = struct.unpack('>I', packet_data[60:64])[0]

                    with self._lock:
                        previous = self._ticks.get(token, {}).get('exchange_timestamp')
                        if previous and exchange_timestamp and exchange_timestamp < previous:
                            continue
                        self._ticks[token] = {
                            'instrument_token': token,
                            'ltp': ltp,
                            'timestamp': now,
                            'packet_len': packet_len,
                            'exchange_timestamp': exchange_timestamp,
                        }
                    self._last_tick_time = now

        except Exception as e:
            log.debug(f"Error parsing binary tick packet: {e}")
