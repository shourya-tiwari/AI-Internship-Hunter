"""Notifications domain (M9, ADR-031).

The first consumer of the ``core/events`` bus: it turns a :class:`DomainEvent` into
one ``notifications`` row per routed channel (rendered at record time, status
``pending``), and a Beat loop delivers them out of band with retry/backoff.
"""
