"""Ports & adapters for external systems (ADR-003).

Each integration exposes a provider-neutral interface plus one or more adapters.
Nothing here may import from ``app.domains``, ``app.pipelines`` or ``app.api``
(enforced by import-linter). Concrete integrations arrive from M2 (sources), M3
(LLM), M4 (enrichment), M6 (Gmail), M9 (notifications).
"""
