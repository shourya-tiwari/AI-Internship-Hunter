"""Analytics + reporting domain (M10, ADR-032).

`activity_log` is the event bus's second consumer - one searchable row per domain
event. `AnalyticsService` aggregates every domain's tables into the operator
dashboard; `pipelines/reporting` renders the daily / weekly / monthly summaries
(idempotent on period key).
"""
