"""Unit tests for the Local Execution Agent core modules."""
import json
import tempfile
from pathlib import Path
import pytest

from agent.security import dpapi_encrypt, dpapi_decrypt, save_secure_credentials, load_secure_credentials
from agent.device import get_persistent_device_id, get_device_info, get_hardware_device_id, get_public_ip
from agent.gtt_manager import GTTOrderManager
from agent.bootstrap import AgentConfig, save_agent_config, load_agent_config


def test_dpapi_encryption_roundtrip():
    """Verifies that bytes encrypted with DPAPI / fallback can be cleanly decrypted."""
    sample = b"SecretToken-1234567890-PostgreSQL-Connection-String"
    cipher = dpapi_encrypt(sample)
    assert cipher != sample
    plain = dpapi_decrypt(cipher)
    assert plain == sample


def test_credentials_save_and_load():
    """Verifies storing and loading sensitive credentials in encrypted form."""
    with tempfile.TemporaryDirectory() as tmp:
        config_dir = Path(tmp)
        creds = {
            'agent_token': 'secret-agent-token-999',
            'database_url': 'postgresql+psycopg://user:pass@host:5432/db',
            'kite_api_key': 'kite_key_123',
        }
        save_secure_credentials(config_dir, creds)
        
        # Ensure credentials.enc exists and does not contain plaintext
        enc_file = config_dir / 'credentials.enc'
        assert enc_file.exists()
        raw_bytes = enc_file.read_bytes()
        assert b'user:pass' not in raw_bytes
        
        loaded = load_secure_credentials(config_dir)
        assert loaded['agent_token'] == 'secret-agent-token-999'
        assert loaded['database_url'] == 'postgresql+psycopg://user:pass@host:5432/db'
        assert loaded['kite_api_key'] == 'kite_key_123'


def test_persistent_device_identity():
    """Verifies hardware device ID persistence across calls."""
    with tempfile.TemporaryDirectory() as tmp:
        config_dir = Path(tmp)
        dev_id1 = get_persistent_device_id(config_dir)
        assert len(dev_id1) > 8
        
        # Second call must read existing persisted ID
        dev_id2 = get_persistent_device_id(config_dir)
        assert dev_id1 == dev_id2
        
        info = get_device_info(config_dir, custom_name="TestRig-1")
        assert info['device_id'] == dev_id1
        assert info['device_name'] == "TestRig-1"
        assert 'os' in info


def test_gtt_segment_validation():
    """Verifies Zerodha Kite GTT order segment validation:
    - Equity (NSE, BSE) & Futures (NFO) supported.
    - Currency Derivatives (CDS, BCD) MUST be rejected with clear error."""
    gtt = GTTOrderManager(api_key="fake_key", access_token="fake_token")
    
    assert gtt.is_segment_supported('NSE') is True
    assert gtt.is_segment_supported('BSE') is True
    assert gtt.is_segment_supported('NFO') is True
    assert gtt.is_segment_supported('MCX') is True
    
    # Currency Derivatives NOT supported by Zerodha GTT
    assert gtt.is_segment_supported('CDS') is False
    assert gtt.is_segment_supported('BCD') is False
    
    # Attempting to place OCO GTT on CDS must raise ValueError
    with pytest.raises(ValueError, match="Zerodha GTT is not supported for exchange CDS"):
        gtt.place_oco_gtt(
            tradingsymbol="USDINR24NOVFUT",
            exchange="CDS",
            last_price=84.50,
            quantity=1,
            target_trigger=84.80,
            target_price=84.80,
            stoploss_trigger=84.20,
            stoploss_price=84.20,
        )


def test_websocket_binary_decoding_and_stale_ticks():
    """Tests KiteTicker binary packet parsing, tick storage, and stale tick rejection (>5s)."""
    import struct
    import time
    from agent.websocket_feed import KiteWebSocketFeed

    feed = KiteWebSocketFeed(api_key="mock_key", access_token="mock_token")
    feed._is_connected = True
    
    # Construct binary packet according to Zerodha protocol:
    # 2 bytes: number of packets (1)
    # 2 bytes: packet length (8 bytes for token + price)
    # 4 bytes: instrument token (256265 = RELIANCE)
    # 4 bytes: price in paise (250550 = 2505.50)
    token = 256265
    raw_price = 250550
    packet = struct.pack(">HHII", 1, 8, token, raw_price)

    # Parse binary packet
    feed._parse_binary_packets(packet)

    # Fresh tick (< 5s)
    fresh_ltp = feed.get_ltp(token, max_age_seconds=5.0)
    assert fresh_ltp == 2505.50

    # Simulate stale tick by modifying timestamp to 10 seconds ago
    with feed._lock:
        feed._ticks[token]['timestamp'] = time.time() - 10.0

    # Stale tick (> 5s) must return None to force REST fallback
    stale_ltp = feed.get_ltp(token, max_age_seconds=5.0)
    assert stale_ltp is None


def test_websocket_subscription_and_dynamic_tokens():
    """Tests instrument token subscription management."""
    from agent.websocket_feed import KiteWebSocketFeed

    feed = KiteWebSocketFeed(api_key="mock_key", access_token="mock_token")
    assert len(feed._tokens) == 0

    feed.subscribe([256265, 738561])
    assert 256265 in feed._tokens
    assert 738561 in feed._tokens

    feed.unsubscribe([738561])
    assert 256265 in feed._tokens
    assert 738561 not in feed._tokens

