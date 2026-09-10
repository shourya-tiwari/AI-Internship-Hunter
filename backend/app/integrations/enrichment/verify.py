"""Email verification: syntax -> MX -> (optional) SMTP RCPT probe (ADR-026).

Pure integration code - no DB. Modes come from
``settings["contacts.email_verification_mode"]``:

* ``off``  - syntax only (offline / CI default via env; nothing leaves the process);
* ``mx``   - syntax + an MX record lookup for the domain (the safe default);
* ``smtp`` - also opens an SMTP conversation to the MX host and issues ``RCPT TO``
  (most accurate, but a live probe can hurt sender reputation - opt in).

A live RCPT probe never *sends* anything; it disconnects after the server's
response code. ``NullEmailVerifier`` and the test fake keep CI fully offline.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

from app.core.logging import get_logger
from app.integrations.enrichment.base import VerificationMethod, VerificationStatus

logger = get_logger(__name__)

VerifyMode = Literal["off", "mx", "smtp"]

# Deliberately permissive - we only need to reject the obviously broken.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ROLE_LOCALPARTS = frozenset(
    {"info", "hello", "contact", "support", "sales", "admin", "team", "jobs", "careers", "hr"}
)


@dataclass(slots=True)
class VerificationResult:
    status: VerificationStatus
    method: VerificationMethod
    mx_host: str | None = None
    is_role_account: bool = False
    detail: str = ""
    checked_at: str = ""

    @classmethod
    def now(cls, **kw: object) -> VerificationResult:
        kw.setdefault("checked_at", datetime.now(UTC).isoformat())
        return cls(**kw)  # type: ignore[arg-type]


def syntax_ok(email: str) -> bool:
    return bool(_EMAIL_RE.match(email.strip()))


def is_role_account(email: str) -> bool:
    local = email.split("@", 1)[0].strip().lower()
    return local in _ROLE_LOCALPARTS


class EmailVerifier(Protocol):
    async def verify(self, email: str) -> VerificationResult: ...


class NullEmailVerifier:
    """Offline verifier: syntax only. Used in CI and ``off`` mode."""

    async def verify(self, email: str) -> VerificationResult:
        if not syntax_ok(email):
            return VerificationResult.now(status="invalid", method="syntax")
        return VerificationResult.now(
            status="unverified", method="syntax", is_role_account=is_role_account(email)
        )


class DnsSmtpEmailVerifier:
    """MX (dnspython) and, in ``smtp`` mode, a live ``RCPT TO`` probe (aiosmtplib)."""

    def __init__(
        self,
        *,
        mode: VerifyMode = "mx",
        probe_from: str = "verify@example.com",
        timeout: float = 8.0,
    ) -> None:
        self._mode = mode
        self._probe_from = probe_from
        self._timeout = timeout

    async def verify(self, email: str) -> VerificationResult:
        email = email.strip()
        if not syntax_ok(email):
            return VerificationResult.now(status="invalid", method="syntax")
        role = is_role_account(email)
        domain = email.split("@", 1)[1].lower()

        mx_hosts = await self._mx_hosts(domain)
        if mx_hosts is None:
            return VerificationResult.now(
                status="unverified",
                method="syntax",
                is_role_account=role,
                detail="mx lookup failed",
            )
        if not mx_hosts:
            return VerificationResult.now(
                status="invalid", method="mx", is_role_account=role, detail="domain has no MX"
            )

        if self._mode != "smtp":
            return VerificationResult.now(
                status="risky" if role else "unverified",
                method="mx",
                mx_host=mx_hosts[0],
                is_role_account=role,
            )

        return await self._smtp_probe(email, mx_hosts, role)

    async def _mx_hosts(self, domain: str) -> list[str] | None:
        try:
            import dns.asyncresolver
            import dns.resolver
        except ImportError:  # pragma: no cover - dep always present in prod
            return None
        try:
            answer = await dns.asyncresolver.resolve(domain, "MX", lifetime=self._timeout)
        except dns.resolver.NXDOMAIN:
            return []
        except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            return []
        except Exception as exc:  # network flakiness must not raise
            logger.info("mx_lookup_failed", domain=domain, error=str(exc))
            return None
        ranked = sorted(
            (
                (
                    int(getattr(record, "preference", 0)),
                    str(getattr(record, "exchange", "")).rstrip("."),
                )
                for record in answer
            ),
            key=lambda pair: pair[0],
        )
        return [host for _, host in ranked if host]

    async def _smtp_probe(self, email: str, mx_hosts: list[str], role: bool) -> VerificationResult:
        try:
            import aiosmtplib
        except ImportError:  # pragma: no cover
            return VerificationResult.now(status="unverified", method="mx", mx_host=mx_hosts[0])
        for host in mx_hosts[:2]:
            try:
                smtp = aiosmtplib.SMTP(hostname=host, port=25, timeout=self._timeout)
                await smtp.connect()
                await smtp.helo()
                await smtp.mail(self._probe_from)
                code, _ = await smtp.rcpt(email)
                await smtp.quit()
            except Exception as exc:
                logger.info("smtp_probe_failed", host=host, error=str(exc))
                continue
            if 200 <= code < 300:
                return VerificationResult.now(
                    status="risky" if role else "deliverable",
                    method="smtp",
                    mx_host=host,
                    is_role_account=role,
                    detail=f"rcpt {code}",
                )
            if code in (550, 551, 553):
                return VerificationResult.now(
                    status="invalid", method="smtp", mx_host=host, detail=f"rcpt {code}"
                )
            return VerificationResult.now(
                status="risky",
                method="smtp",
                mx_host=host,
                is_role_account=role,
                detail=f"rcpt {code}",
            )
        return VerificationResult.now(
            status="risky",
            method="mx",
            mx_host=mx_hosts[0],
            is_role_account=role,
            detail="smtp probe inconclusive",
        )


def build_verifier(settings_map: dict[str, object]) -> EmailVerifier:
    mode = str(settings_map.get("contacts.email_verification_mode", "mx")).lower()
    if mode not in ("off", "mx", "smtp"):
        mode = "mx"
    if mode == "off":
        return NullEmailVerifier()
    probe_from = str(settings_map.get("contacts.smtp_probe_from", "") or "verify@example.com")
    return DnsSmtpEmailVerifier(mode=mode, probe_from=probe_from)  # type: ignore[arg-type]
