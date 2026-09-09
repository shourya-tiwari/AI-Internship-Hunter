"""Deterministic resume matcher (ADR-027) - no AI.

Maps a company's AI domains + research tech stack + the matched job title to a
``resumes.key``. Falls back to the ``is_default`` resume when nothing matches.
"""

from __future__ import annotations

from collections.abc import Iterable

# key -> keywords that select it (checked against ai_domains + stack + job title).
_KEY_SIGNALS: dict[str, tuple[str, ...]] = {
    "robotics": ("robotics", "autonomous-driving", "ros", "control", "perception", "slam"),
    "cv": ("cv", "computer vision", "vision", "image", "detection", "segmentation"),
    "nlp": ("nlp", "rag", "llm", "language", "transformer", "retrieval", "agents"),
    "llm": ("llm", "rag", "agents", "prompt", "fine-tun", "inference", "generative"),
    "ml-infra": ("ml-infra", "ml-platform", "mlops", "training", "gpu", "kubernetes", "pipeline"),
    "backend": ("backend", "api", "distributed", "database", "golang", "rust", "microservice"),
}
# Preferred order when several keys match.
_PRIORITY = ("robotics", "cv", "ml-infra", "nlp", "llm", "backend", "general")


def _norm(values: Iterable[str]) -> str:
    return " ".join(v.lower() for v in values if v)


def match_resume_key(
    *,
    available_keys: set[str],
    ai_domains: Iterable[str],
    stack: Iterable[str],
    job_title: str | None,
    default_key: str | None,
) -> str | None:
    """Return the best available ``resumes.key``, or ``default_key`` / ``None``."""
    haystack = _norm([*ai_domains, *stack, job_title or ""])
    hits = {
        key
        for key, signals in _KEY_SIGNALS.items()
        if key in available_keys and any(sig in haystack for sig in signals)
    }
    for key in _PRIORITY:
        if key in hits:
            return key
    if "general" in available_keys:
        return "general"
    return default_key
