"""Deterministic internship / early-career classification (rules only, ROADMAP.md M1)."""

from __future__ import annotations

import re

_INTERNSHIP = re.compile(
    r"\b(intern|internship|co[-\s]?op|trainee|apprentice(ship)?|working student|"
    r"industrial placement|summer analyst|praktik)\b",
    re.IGNORECASE,
)
_EARLY_CAREER = re.compile(
    r"\b(new ?grad(uate)?|entry[-\s]?level|junior|jr\.?|early[-\s]?career|"
    r"campus|university (grad|hire)|graduate (program|programme|scheme|engineer|developer|"
    r"analyst)|rotational program)\b",
    re.IGNORECASE,
)


class JobClassification:
    __slots__ = ("is_early_career", "is_internship")

    def __init__(self, is_internship: bool, is_early_career: bool) -> None:
        self.is_internship = is_internship
        self.is_early_career = is_early_career


def classify_job(title: str, description: str | None = None) -> JobClassification:
    haystack = f"{title}\n{description or ''}"
    is_internship = bool(_INTERNSHIP.search(haystack))
    is_early_career = is_internship or bool(_EARLY_CAREER.search(haystack))
    return JobClassification(is_internship, is_early_career)
