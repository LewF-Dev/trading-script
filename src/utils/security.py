"""
Security utilities: credential management and webhook signature verification.

Credentials are loaded from environment variables only — never from config
files or source code. This module provides a single access point so the
rest of the codebase never reads os.environ directly.
"""

from __future__ import annotations

import hmac
import hashlib
import os
from functools import lru_cache

import structlog

log = structlog.get_logger(__name__)


class CredentialError(RuntimeError):
    """Raised when a required credential is missing."""


@lru_cache(maxsize=None)
def get_webhook_secret() -> str:
    """Return the TradingView webhook HMAC secret from the environment."""
    secret = os.environ.get("WEBHOOK_SECRET", "")
    if not secret:
        log.warning("security.no_webhook_secret", advice="Set WEBHOOK_SECRET env var for production")
    return secret


@lru_cache(maxsize=None)
def get_broker_api_key() -> str:
    key = os.environ.get("BROKER_API_KEY", "")
    if not key:
        log.warning("security.no_broker_api_key")
    return key


@lru_cache(maxsize=None)
def get_broker_url() -> str:
    return os.environ.get("BROKER_URL", "")


def verify_hmac_signature(body: bytes, signature: str, secret: str) -> bool:
    """
    Verify a TradingView HMAC-SHA256 webhook signature.

    Returns False (not raises) on mismatch to allow the caller to return
    a 401 without leaking timing information via exceptions.
    """
    if not secret:
        return True  # signature verification disabled

    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def redact(value: str, visible_chars: int = 4) -> str:
    """Return a redacted version of a credential for safe logging."""
    if len(value) <= visible_chars:
        return "***"
    return value[:visible_chars] + "***"
