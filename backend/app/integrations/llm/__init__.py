"""LLM provider abstraction (ADR-010 / ADR-025).

Layout:

* ``base`` - the ``LLMProvider`` protocol + DTOs + error types.
* ``openai_compat`` / ``openai_provider`` / ``openrouter`` - HTTP adapters (no SDK).
* ``echo_provider`` - deterministic offline provider for CI / keyless dev.
* ``pricing`` - model price table + cost arithmetic.
* ``router`` - task-based model routing with transient retry + fallback.
* ``prompts`` - versioned templates + active-version resolution.

This package is pure: it never imports ``app.domains`` / ``app.pipelines``. The
response cache + cost ledger live in ``app.domains.ai``.
"""
