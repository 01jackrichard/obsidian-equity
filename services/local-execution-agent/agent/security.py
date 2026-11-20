"""Local credential protection using Windows DPAPI with portable fallback."""
import ctypes
import os
import sys
import base64
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

log = logging.getLogger('execution_agent.security')

IS_WINDOWS = sys.platform.startswith('win')

if IS_WINDOWS:
    import ctypes.wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [
            ('cbData', ctypes.wintypes.DWORD),
            ('pbData', ctypes.POINTER(ctypes.c_byte)),
        ]

    CryptProtectData = ctypes.windll.crypt32.CryptProtectData
    CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.wintypes.LPCWSTR,
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    CryptProtectData.restype = ctypes.wintypes.BOOL

    CryptUnprotectData = ctypes.windll.crypt32.CryptUnprotectData
    CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.POINTER(ctypes.wintypes.LPWSTR),
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    CryptUnprotectData.restype = ctypes.wintypes.BOOL


def dpapi_encrypt(plaintext: bytes) -> bytes:
    """Encrypts bytes using Windows DPAPI (bound to current Windows user)."""
    if not IS_WINDOWS:
        # Portable base64 fallback for testing / non-Windows
        return b'FALLBACK:' + base64.b64encode(plaintext)

    blob_in = DATA_BLOB(len(plaintext), ctypes.cast(plaintext, ctypes.POINTER(ctypes.c_byte)))
    blob_out = DATA_BLOB()

    if not CryptProtectData(ctypes.byref(blob_in), 'MatrixMarketExecutionAgent', None, None, None, 0, ctypes.byref(blob_out)):
        raise RuntimeError('Windows DPAPI encryption failed (CryptProtectData error)')

    ciphertext = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    return ciphertext


def dpapi_decrypt(ciphertext: bytes) -> bytes:
    """Decrypts bytes using Windows DPAPI."""
    if not IS_WINDOWS or ciphertext.startswith(b'FALLBACK:'):
        raw = ciphertext[len(b'FALLBACK:'):] if ciphertext.startswith(b'FALLBACK:') else ciphertext
        return base64.b64decode(raw)

    blob_in = DATA_BLOB(len(ciphertext), ctypes.cast(ciphertext, ctypes.POINTER(ctypes.c_byte)))
    blob_out = DATA_BLOB()

    if not CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise RuntimeError('Windows DPAPI decryption failed (CryptUnprotectData error)')

    plaintext = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    ctypes.windll.kernel32.LocalFree(blob_out.pbData)
    return plaintext


def save_secure_credentials(config_dir: Path, creds: Dict[str, Any]) -> None:
    """Saves sensitive credentials encrypted with Windows DPAPI to credentials.enc."""
    config_dir.mkdir(parents=True, exist_ok=True)
    raw_json = json.dumps(creds).encode('utf-8')
    encrypted_bytes = dpapi_encrypt(raw_json)
    cred_file = config_dir / 'credentials.enc'
    cred_file.write_bytes(encrypted_bytes)
    log.info(f"Credentials encrypted and saved to {cred_file.name}")


def load_secure_credentials(config_dir: Path) -> Dict[str, Any]:
    """Loads and decrypts credentials from credentials.enc."""
    cred_file = config_dir / 'credentials.enc'
    if not cred_file.exists():
        return {}
    try:
        encrypted_bytes = cred_file.read_bytes()
        decrypted_bytes = dpapi_decrypt(encrypted_bytes)
        return json.loads(decrypted_bytes.decode('utf-8'))
    except Exception as e:
        log.error(f"Failed to decrypt credentials from {cred_file}: {e}")
        return {}


def sanitize_url(url: str) -> str:
    """Removes user password from database URLs for safe logging."""
    if not url:
        return ''
    import re
    return re.sub(r':([^@]+)@', r':********@', url)
