"""Symmetric encryption for secrets at rest (Gmail OAuth tokens, M6).

`oauth_tokens` rows are encrypted with Fernet (AES-128-CBC + HMAC) before they are
written and decrypted on read, so a database dump never exposes usable tokens.
The key comes from ``TOKEN_ENCRYPTION_KEY`` (a urlsafe-base64 32-byte Fernet key);
generate one with ``python -c "from cryptography.fernet import Fernet;
print(Fernet.generate_key().decode())"`` and rotate by re-encrypting.
"""

from __future__ import annotations

from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class TokenCryptoError(RuntimeError):
    """Encryption is misconfigured or a ciphertext could not be decrypted."""


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    key = get_settings().token_encryption_key
    if not key:
        raise TokenCryptoError(
            "TOKEN_ENCRYPTION_KEY is not set - cannot store or read Gmail OAuth tokens"
        )
    try:
        return Fernet(key.encode() if isinstance(key, str) else key)
    except (ValueError, TypeError) as exc:  # malformed key
        raise TokenCryptoError(f"TOKEN_ENCRYPTION_KEY is not a valid Fernet key: {exc}") from exc


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise TokenCryptoError("stored token could not be decrypted (wrong key?)") from exc


def is_configured() -> bool:
    try:
        _fernet()
    except TokenCryptoError:
        return False
    return True
