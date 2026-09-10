"""Unit tests for the rules-first reply classifier (M8)."""

from __future__ import annotations

import pytest

from app.domains.threads.classify import classify
from app.domains.threads.enums import ReplyIntent


def _c(
    subject: str = "",
    body: str = "",
    headers: dict[str, str] | None = None,
    frm: str = "x@a.io",
):
    return classify(headers=headers or {}, subject=subject, body=body, from_email=frm)


def test_out_of_office_is_auto_reply() -> None:
    c = _c(subject="Automatic reply: your message", body="I am out of office until Monday.")
    assert c.is_auto_reply and not c.is_ndr and c.intent is ReplyIntent.AUTO_REPLY


def test_auto_submitted_header_is_auto_reply() -> None:
    c = _c(subject="Re: Intro", body="away", headers={"auto-submitted": "auto-replied"})
    assert c.is_auto_reply


def test_ndr_from_mailer_daemon() -> None:
    c = _c(
        subject="Delivery Status Notification (Failure)",
        body="Your message to bob@acme.ai was rejected. 550 user unknown",
        frm="mailer-daemon@googlemail.com",
        headers={"from": "mailer-daemon@googlemail.com"},
    )
    assert c.is_ndr and c.intent is ReplyIntent.BOUNCE
    assert c.ndr_recipient == "bob@acme.ai"


def test_ndr_x_failed_recipients_header() -> None:
    c = _c(subject="Undeliverable", body="failed", headers={"x-failed-recipients": "sam@x.io"})
    assert c.is_ndr and c.ndr_recipient == "sam@x.io"


@pytest.mark.parametrize(
    ("body", "intent"),
    [
        ("Not interested, please remove me.", ReplyIntent.REJECTION),
        ("Let's set up a call this week!", ReplyIntent.POSITIVE),
        ("Can you tell me more about the role?", ReplyIntent.QUESTION),
        ("Reach out to Priya, she handles hiring.", ReplyIntent.REFERRAL),
        ("Not right now, maybe circle back next quarter.", ReplyIntent.NOT_NOW),
        ("Got it, thanks.", ReplyIntent.OTHER),
    ],
)
def test_intent_rules(body: str, intent: ReplyIntent) -> None:
    c = _c(subject="Re: Intro", body=body)
    assert not c.is_auto_reply and not c.is_ndr and c.intent is intent
