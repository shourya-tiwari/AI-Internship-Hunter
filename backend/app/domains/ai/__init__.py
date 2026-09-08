"""AI cost ledger + response cache (ADR-010).

Owns the ``llm_calls`` table: the deduplicating response cache (unique
``cache_key``) and the spend ledger that backs the monthly AI budget guard and
``GET /analytics/ai-spend``. Pure persistence + accounting - it never imports
``app.integrations.llm``; the pipeline wires the router to this ledger.
"""
