"""Unit tests for email verification helpers + the offline verifier."""

from __future__ import annotations

import pytest

from app.integrations.enrichment.verify import (
    DnsSmtpEmailVerifier,
    NullEmailVerifier,
    build_verifier,
    is_role_account,
    syntax_ok,
)


@pytest.mark.parametrize(
    ("email", "ok"),
    [
        ("jane.doe@acme.ai", True),
        ("jane@sub.acme.co.uk", True),
        ("not-an-email", False),
        ("missing@domain", False),
        ("@acme.ai", False),
        ("spaces here@acme.ai", False),
    ],
)
def test_syntax_ok(email: str, ok: bool) -> None:
    assert syntax_ok(email) is ok


def test_role_account_detection() -> None:
    assert is_role_account("info@acme.ai")
    assert is_role_account("JOBS@acme.ai")
    assert not is_role_account("jane.doe@acme.ai")


async def test_null_verifier_is_syntax_only() -> None:
    verifier = NullEmailVerifier()
    good = await verifier.verify("jane.doe@acme.ai")
    assert good.status == "unverified" and good.method == "syntax"

    bad = await verifier.verify("nope")
    assert bad.status == "invalid"


def test_build_verifier_modes() -> None:
    assert isinstance(
        build_verifier({"contacts.email_verification_mode": "off"}), NullEmailVerifier
    )
    assert isinstance(
        build_verifier({"contacts.email_verification_mode": "mx"}), DnsSmtpEmailVerifier
    )
    assert isinstance(build_verifier({}), DnsSmtpEmailVerifier)  # default = mx


async def test_dns_verifier_rejects_bad_syntax_without_network() -> None:
    # invalid syntax never reaches DNS
    result = await DnsSmtpEmailVerifier(mode="mx").verify("bogus")
    assert result.status == "invalid" and result.method == "syntax"
