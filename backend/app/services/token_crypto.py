"""Encryption at rest for third-party OAuth tokens (currently Gmail).

Tokens are encrypted with Fernet (AES-128-CBC + HMAC-SHA256, from the
``cryptography`` package) under a key supplied via the
``TOKEN_ENCRYPTION_KEY`` environment variable — a urlsafe-base64-encoded
32-byte key, as produced by ``Fernet.generate_key()`` (see
docs/gmail-sync.md for how to generate one).

Fail closed: when the key is missing or malformed, encrypting raises
:class:`TokenEncryptionNotConfigured` instead of ever falling back to
storing plaintext, and decrypting raises rather than returning anything.
Callers treat that as "connector not configured". The key is read from the
environment on every call so rotating it (and tests) need no restart-time
caching tricks; the cost is negligible next to a network round-trip.
"""

import os

from cryptography.fernet import Fernet, InvalidToken

ENV_VAR = "TOKEN_ENCRYPTION_KEY"


class TokenEncryptionNotConfigured(RuntimeError):
    """TOKEN_ENCRYPTION_KEY is missing or not a valid Fernet key."""


class TokenDecryptionError(RuntimeError):
    """Ciphertext could not be decrypted (wrong key or corrupted value)."""


def _fernet() -> Fernet:
    key = os.getenv(ENV_VAR, "").strip()
    if not key:
        raise TokenEncryptionNotConfigured(
            f"{ENV_VAR} is not set; refusing to store tokens unencrypted"
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise TokenEncryptionNotConfigured(
            f"{ENV_VAR} is not a valid Fernet key (urlsafe-base64 32 bytes)"
        ) from exc


def is_configured() -> bool:
    try:
        _fernet()
    except TokenEncryptionNotConfigured:
        return False
    return True


def encrypt_token(plaintext: str) -> str:
    """Encrypt a token for storage. Raises if no key is configured."""
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str) -> str:
    """Decrypt a stored token. Raises on missing key or bad ciphertext."""
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise TokenDecryptionError(
            "stored token could not be decrypted; reconnect the account"
        ) from exc
