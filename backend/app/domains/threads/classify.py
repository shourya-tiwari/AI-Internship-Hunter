"""Inbound-reply classification - rules first (M8, ADR-030).

Order matters: an out-of-office auto-reply and a bounce NDR must be recognised
*before* intent, because they must never count as a genuine human reply. The
optional cheap LLM (``replies.classifier_llm_enabled``) only refines an ``other``
intent - it is never trusted to override the auto-reply / NDR verdict.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.domains.threads.enums import ReplyIntent

_OOO_SUBJECT = re.compile(
    r"\b(out of (the )?office|auto[- ]?reply|automatic reply|on vacation|on leave|"
    r"away from my (mail|desk)|abwesenheit)\b",
    re.IGNORECASE,
)
_NDR_FROM = re.compile(r"\b(mailer-daemon|postmaster|no-?reply@)\b", re.IGNORECASE)
_NDR_SUBJECT = re.compile(
    r"\b(delivery status notification|undeliverable|undelivered mail|mail delivery failed|"
    r"returned mail|failure notice)\b",
    re.IGNORECASE,
)
_NDR_RECIPIENT = re.compile(
    r"(?:to|recipient|address)[:\s]+<?([\w.+-]+@[\w.-]+\.\w+)>?", re.IGNORECASE
)

_REJECT = re.compile(
    r"\b(not interested|no thanks|no thank you|unsubscribe|remove me|please stop|"
    r"we(?:'re| are) not hiring|not a fit|no (?:current )?openings)\b",
    re.IGNORECASE,
)
_NOT_NOW = re.compile(
    r"\b(not (?:right )?now|circle back|later this year|next quarter|reach out (?:again )?in|"
    r"check back|keep you in mind|not at this time)\b",
    re.IGNORECASE,
)
_REFERRAL = re.compile(
    r"\b(reach out to|connect(?:ing)? you with|forwarded (?:this |your )|loop(?:ing)? in|"
    r"talk to|the right person is|cc'?ing)\b",
    re.IGNORECASE,
)
_POSITIVE = re.compile(
    r"\b(interested|let'?s (?:chat|talk|connect|set up)|happy to|sounds good|"
    r"send (?:me )?your (?:resume|cv)|book (?:a )?time|calendar|call this week|"
    r"schedule (?:a )?(?:call|chat))\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class Classification:
    is_auto_reply: bool
    is_ndr: bool
    intent: ReplyIntent
    ndr_recipient: str | None = None


def classify(
    *, headers: dict[str, str], subject: str, body: str, from_email: str
) -> Classification:
    subject = subject or ""
    body = body or ""
    text = f"{subject}\n{body}"

    # 1. bounce / NDR
    auto_submitted = headers.get("auto-submitted", "").lower()
    from_h = (headers.get("from", "") or from_email).lower()
    failed_recipient = headers.get("x-failed-recipients", "").strip().lower()
    if _NDR_FROM.search(from_h) or _NDR_SUBJECT.search(subject) or failed_recipient:
        recipient = failed_recipient or None
        if not recipient:
            m = _NDR_RECIPIENT.search(body)
            recipient = m.group(1).lower() if m else None
        return Classification(
            is_auto_reply=False,
            is_ndr=True,
            intent=ReplyIntent.BOUNCE,
            ndr_recipient=recipient,
        )

    # 2. out-of-office / vacation auto-reply
    if (
        auto_submitted in ("auto-replied", "auto-generated", "auto-notified")
        or _OOO_SUBJECT.search(subject)
        or headers.get("x-autoreply") == "yes"
        or headers.get("x-autorespond")
        or headers.get("precedence", "").lower() in ("bulk", "auto_reply", "junk")
    ):
        return Classification(is_auto_reply=True, is_ndr=False, intent=ReplyIntent.AUTO_REPLY)

    # 3. intent (a genuine human reply)
    if _REJECT.search(text):
        intent = ReplyIntent.REJECTION
    elif _REFERRAL.search(text):
        intent = ReplyIntent.REFERRAL
    elif _NOT_NOW.search(text):
        intent = ReplyIntent.NOT_NOW
    elif _POSITIVE.search(text):
        intent = ReplyIntent.POSITIVE
    elif "?" in body:
        intent = ReplyIntent.QUESTION
    else:
        intent = ReplyIntent.OTHER
    return Classification(is_auto_reply=False, is_ndr=False, intent=intent)


_SENTIMENT_FOR = {
    ReplyIntent.POSITIVE: "positive",
    ReplyIntent.QUESTION: "interested",
    ReplyIntent.REFERRAL: "interested",
    ReplyIntent.NOT_NOW: "not_now",
    ReplyIntent.REJECTION: "rejection",
    ReplyIntent.AUTO_REPLY: "auto_reply",
    ReplyIntent.OTHER: "neutral",
    ReplyIntent.BOUNCE: "unknown",
}


def sentiment_for(intent: ReplyIntent) -> str:
    return _SENTIMENT_FOR.get(intent, "unknown")
