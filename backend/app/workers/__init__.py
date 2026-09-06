"""Celery worker + Beat.

Beat owns only the infrastructure-periodic tasks (draining the email queue, renewing
the Gmail watch, transient retries). Business schedules live in n8n. See
ARCHITECTURE.md section 10 and DECISIONS.md ADR-005 / ADR-007.
"""
