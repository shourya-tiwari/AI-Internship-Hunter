"""Send-time compliance guards (M11, docs/DELIVERABILITY.md).

The outreach prompt already asks the LLM for an opt-out line, and the
personalization score checks for one - but neither is a hard guarantee. This is:
every email the dispatcher sends gets a plain-text opt-out footer appended if the
body does not already contain an unambiguous opt-out phrase. Cheap insurance for
CAN-SPAM / PECR and for spam-folder placement.
"""

from __future__ import annotations

import re

_OPT_OUT_MARKERS = re.compile(
    r"reply\s+stop|unsubscribe|opt[\s-]?out|no longer (?:wish|want) to|"
    r"don'?t (?:want|wish) (?:to hear|me to follow)",
    re.IGNORECASE,
)

_FOOTER = "\n\nIf you'd rather not hear from me again, just reply STOP and I won't follow up."


def has_opt_out(body: str) -> bool:
    return bool(_OPT_OUT_MARKERS.search(body or ""))


def ensure_opt_out_footer(body: str) -> str:
    """Return ``body`` unchanged if it already has an opt-out line, else append one."""
    if has_opt_out(body):
        return body
    return body.rstrip() + _FOOTER
