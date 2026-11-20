"""Structured rotating logging with automated credential redaction."""
import logging
import os
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

REDACT_PATTERNS = [
    re.compile(r'(?i)(token[=:\s"]+)([a-zA-Z0-9_\-\.]{12,})'),
    re.compile(r'(?i)(secret[=:\s"]+)([a-zA-Z0-9_\-\.]{12,})'),
    re.compile(r'(?i)(password[=:\s"]+)([^\s",]+)'),
    re.compile(r'(?i)(api_key[=:\s"]+)([a-zA-Z0-9]{8,})'),
    re.compile(r'(?i)(encryption_key[=:\s"]+)([a-zA-Z0-9_\-=]{20,})'),
    re.compile(r'(?i)(postgres(?:ql)?(?:\+psycopg)?:\/\/[^:]+:)([^@]+)(@)'),
]


class RedactingFormatter(logging.Formatter):
    """Formatter that redacts sensitive keys, tokens, and database passwords."""

    def format(self, record: logging.LogRecord) -> str:
        orig = super().format(record)
        msg = orig
        for pattern in REDACT_PATTERNS:
            if 'postgres' in pattern.pattern:
                msg = pattern.sub(r'\1********\3', msg)
            else:
                msg = pattern.sub(r'\1********', msg)
        return msg


def setup_logging(logs_dir: Path, log_level: str = 'INFO') -> logging.Logger:
    """Configures console and rotating file loggers with redaction."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / 'agent.log'

    logger = logging.getLogger('execution_agent')
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    logger.propagate = False

    # Clear existing handlers
    if logger.hasHandlers():
        logger.handlers.clear()

    formatter = RedactingFormatter(
        fmt='%(asctime)s [%(levelname)s] [%(name)s] %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    )

    # Rotating file handler (10 MB per file, max 5 backups)
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding='utf-8',
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger
