"""Unit tests for the Gmail-token encryption helper (M6)."""

from __future__ import annotations

import pytest

from app.core import crypto
from app.core.crypto import TokenCryptoError, decrypt, encrypt


def test_roundtrip() -> None:
    secret = "ya29.some-google-access-token"
    ciphertext = encrypt(secret)
    assert ciphertext != secret
    assert decrypt(ciphertext) == secret


def test_ciphertext_is_not_stable() -> None:
    # Fernet embeds a timestamp + IV, so two encryptions of the same value differ
    assert encrypt("x") != encrypt("x")


def test_decrypt_rejects_garbage() -> None:
    with pytest.raises(TokenCryptoError):
        decrypt("not-a-valid-fernet-token")


def test_missing_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    crypto._fernet.cache_clear()
    get_settings.cache_clear()
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", "")
    try:
        assert crypto.is_configured() is False
        with pytest.raises(TokenCryptoError):
            encrypt("x")
    finally:
        crypto._fernet.cache_clear()
        get_settings.cache_clear()
