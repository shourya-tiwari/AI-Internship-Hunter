"""Default runtime settings.

This dict is the canonical set of behaviour knobs and their safe defaults. The seed
migration (``0002_seed_defaults``) inserts the same values into the ``settings``
table; :func:`app.domains.settings.service.get_settings_map` merges DB overrides on
top of this so the application is sane even before seeding.

When you add or change a key here, add a matching change to the seed migration.
Keys are dotted; the API groups them by their first segment (API_SPEC.md section 4.10).
"""

from __future__ import annotations

from typing import Any

DEFAULT_SETTINGS: dict[str, Any] = {
    # -- Outreach / sending (ADR-013) -----------------------------------------
    "sending.default_mode": "manual",
    "sending.daily_cap": 20,
    "sending.hourly_cap": 5,
    "sending.per_company_cooldown_days": 7,
    "sending.window": {"start": "09:00", "end": "18:00", "timezone": "Asia/Kolkata"},
    "sending.min_gap_seconds": 900,
    "sending.max_gap_seconds": 7200,
    "sending.warmup": {"enabled": True, "start_cap": 5, "step": 5, "every_days": 2},
    "sending.global_paused": False,
    "sending.bounce_rate_pause_threshold": 0.08,
    # -- Email queue dispatcher (M6, ADR-028) ------------------------------
    "sending.max_attempts": 5,
    "sending.retry_base_seconds": 300,
    # -- Bulk Automation mode (M7, ADR-029) -------------------------------
    # {"company:<uuid>": "manual"|"bulk", "priority:dream": "bulk", ...}
    "sending.mode_overrides": {},
    # rolling window + minimum sample for the bounce-rate auto-pause guard
    "sending.bounce_rate_window_hours": 24,
    "sending.bounce_rate_min_sample": 10,
    # -- Outreach generation (M5, ADR-027) ----------------------------------
    "outreach.enabled_types": ["cold_email", "linkedin_request", "follow_up_1", "follow_up_2"],
    "outreach.batch_limit": 15,
    # Q5: a sub-threshold draft is regenerated once with the failed checks fed back.
    "outreach.regenerate_on_low_score": True,
    # -- Follow-ups ---------------------------------------------------------------
    "followups.enabled": True,
    "followups.max": 2,
    "followups.gap_days_1": 3,
    "followups.gap_days_2": 5,
    # a thread with no reply after max follow-ups closes this many days after the last send (M8)
    "followups.close_grace_days": 2,
    # -- Reply detection (M8, ADR-030) -----------------------------------
    # inbox poll query used as the fallback when no gmail history_id is stored yet
    "replies.poll_query": "in:inbox newer_than:2d",
    "replies.classifier_llm_enabled": False,
    # -- Discovery providers (ADR-008 / ADR-011) -----------------------------
    "providers.enabled": ["greenhouse", "lever", "ashby", "yc"],
    "providers.config": {},
    # -- Contact discovery + email enrichment (ADR-026 / compliance.md) ------
    "contacts.people_providers": ["site_pages", "job_postings"],
    "contacts.enrichment_providers": ["pattern"],
    # off | mx | smtp  (smtp opens a live RCPT probe - opt in)
    "contacts.email_verification_mode": "mx",
    "contacts.smtp_probe_from": "",
    "contacts.discovery_batch_limit": 20,
    # a verified pattern/provider email below this confidence is kept as a
    # candidate but not promoted to contacts.email.
    "contacts.min_email_confidence": 0.5,
    # EU/UK contacts are held for manual review before any automated outreach.
    "contacts.eu_review_required": True,
    # -- AI (ADR-010 / ADR-025) -----------------------------------------------
    "ai.monthly_budget_usd": 20,
    "ai.personalization_threshold": 70,
    "ai.prompt_versions": {},
    "ai.model_routing": {
        "research": "openai:gpt-4o",
        "why_company": "openai:gpt-4o-mini",
        "score": "openai:gpt-4o-mini",
        "classify": "openai:gpt-4o-mini",
        "outreach_cold": "openai:gpt-4o",
        "outreach_linkedin": "openai:gpt-4o-mini",
        "outreach_followup": "openai:gpt-4o-mini",
        "personalization_score": "openai:gpt-4o-mini",
    },
    "ai.model_fallback": {
        "research": "openrouter:openai/gpt-4o",
        "why_company": "openrouter:openai/gpt-4o-mini",
        "outreach_cold": "openrouter:openai/gpt-4o",
        "personalization_score": "openrouter:openai/gpt-4o-mini",
    },
    # Per-model price overrides ({"<model>": [in_per_1m, out_per_1m]}); empty = use the
    # built-in table in integrations/llm/pricing.py.
    "ai.model_prices": {},
    "ai.max_retries": 2,
    # A company is re-researched when its research is older than this or its prompt
    # version changed.
    "ai.research_stale_days": 30,
    "ai.research_batch_limit": 25,
    "ai.news_lookup_enabled": True,
    # -- Company scoring rubric weights (0-1) --------------------------------
    "scoring.weights": {
        "ai_domain_match": 0.30,
        "has_internship_role": 0.25,
        "hiring_recency": 0.15,
        "small_team": 0.10,
        "stack_match": 0.10,
        "location_fit": 0.10,
    },
    # -- Notifications (M9, ADR-031) ------------------------------------------
    "notifications.enabled": True,
    # per-event -> [channel, ...] routing matrix. An event absent here falls back
    # to notifications.default_channels iff it is a HIGH_SIGNAL_EVENTS member.
    "notifications.routes": {},
    # channels used for high-signal events when no explicit route is set
    "notifications.default_channels": ["telegram"],
    "notifications.max_attempts": 5,
    "notifications.retry_base_seconds": 60,
    # -- Data retention / purge (M11, ADR-034) ------------------------------
    "retention.activity_log_days": 180,
    "retention.llm_calls_days": 120,
    "retention.raw_payload_days": 90,
    "retention.pipeline_run_days": 90,
    "retention.notification_days": 90,
    "retention.idempotency_key_hours": 48,
    # GDPR: unengaged contacts (no outreach, no thread) are hard-deleted + suppressed
    # after this many days. docs/compliance.md.
    "retention.unengaged_contact_days": 365,
}

# Prefixes that a settings key must start with to be accepted by PATCH /settings.
KNOWN_PREFIXES: tuple[str, ...] = (
    "sending.",
    "outreach.",
    "followups.",
    "providers.",
    "contacts.",
    "replies.",
    "ai.",
    "scoring.",
    "notifications.",
    "retention.",
)
