"""Operational domain (M11, ADR-033).

Production-hardening plumbing that has no product surface of its own:

* ``dead_letter_tasks`` - a Celery task that exhausts its retries lands here with
  its args + traceback, requeueable from ``/admin/dead-letters``.
* ``idempotency_keys`` - a replay cache for the ``POST /pipeline/stages/*:run``
  endpoints so an ``Idempotency-Key`` retried by n8n does not double-trigger.
* metrics + diagnostics - a Prometheus exposition and a JSON operational snapshot.
"""
