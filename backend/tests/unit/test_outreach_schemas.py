"""Unit tests for the lenient outreach LLM-output schemas (ADR-027)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.domains.outreach.schemas import OutreachDraft, PersonalizationScore


def test_draft_ignores_unknown_fields_and_strips_body() -> None:
    draft = OutreachDraft.model_validate(
        {"subject": " Hi ", "body": "  hello there  ", "nonsense": 1}
    )
    assert draft.subject == "Hi"
    assert draft.body == "hello there"
    assert draft.why_this_company == []


def test_draft_rejects_empty_body() -> None:
    with pytest.raises(ValidationError):
        OutreachDraft.model_validate({"subject": "x", "body": "   "})


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(150, 100), (-5, 0), ("73", 73), (72.6, 73), ("bad", 0), (None, 0)],
)
def test_score_is_clamped_and_coerced(raw: object, expected: int) -> None:
    assert PersonalizationScore.model_validate({"score": raw}).score == expected


def test_failed_labels_lists_only_failed_named_checks() -> None:
    score = PersonalizationScore.model_validate(
        {
            "score": 60,
            "checks": [
                {"label": "mentions_product", "passed": True},
                {"label": "has_opt_out", "passed": False},
                {"label": "", "passed": False},
            ],
        }
    )
    assert score.failed_labels() == ["has_opt_out"]
