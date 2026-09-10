"""Application configuration.

This holds *environment* configuration only - connection strings, secrets, and
deploy-time flags. Runtime *behaviour* knobs (send caps, enabled providers, prompt
versions, ...) live in the ``settings`` database table instead, so they can be changed
from the UI without a redeploy. See DECISIONS.md ADR-007 and DATABASE.md section 7.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

Environment = Literal["local", "ci", "staging", "production"]
AuthMode = Literal["dev", "supabase"]


class Settings(BaseSettings):
    """Environment-driven configuration, loaded once and cached."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # -- General ---------------------------------------------------------------
    environment: Environment = "local"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    project_name: str = "AI Internship Hunter"

    # -- Database -----------------------------------------------------------------
    # SQLAlchemy 2.0 URL using the psycopg (v3) driver.
    database_url: str = "postgresql+psycopg://aih:aih@localhost:5432/aih"
    # Used by the test-suite; falls back to ``database_url`` with a ``_test`` suffix.
    test_database_url: str | None = None
    db_echo: bool = False
    db_pool_size: int = 5
    db_max_overflow: int = 10

    # -- Redis / Celery ---------------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"

    # -- Auth -----------------------------------------------------------------------
    auth_mode: AuthMode = "dev"
    # ``dev`` mode: this static bearer token authenticates the owner.
    dev_owner_token: str = "dev-owner-token"
    # Shared secret presented by n8n (and other trusted automation) on pipeline calls.
    service_token: str = "dev-service-token"
    owner_email: str | None = None

    # -- Supabase (only required when auth_mode == "supabase") --------------------
    supabase_url: str | None = None
    supabase_jwt_secret: str | None = None
    supabase_jwt_aud: str = "authenticated"

    # -- Observability ------------------------------------------------------------
    log_level: str = "INFO"
    log_json: bool = True
    # OpenTelemetry (M11). Off unless enabled AND the `otel` extra is installed.
    # `pip install -e ".[otel]"`; set OTEL_EXPORTER_OTLP_ENDPOINT to your collector.
    otel_enabled: bool = False
    otel_service_name: str = "aih-backend"
    otel_exporter_otlp_endpoint: str | None = None

    # -- LLM / AI research (M3, ADR-010 / ADR-025) ---------------------------
    # Behaviour knobs (routing, budget, prompt versions) live in the ``settings``
    # table; only credentials and endpoints are environment config.
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openrouter_api_key: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_referer: str | None = None
    openrouter_title: str | None = "AI Internship Hunter"
    ai_http_timeout: float = 60.0
    # Force the deterministic offline provider even if keys are present (tests / demos).
    ai_offline: bool = False

    # -- Gmail sending (M6, ADR-028) ---------------------------------------
    # OAuth client for the dedicated Google Workspace sending account (Q2).
    google_client_id: str | None = None
    google_client_secret: str | None = None
    # Where Google redirects after consent (a frontend page that POSTs the code to
    # /api/v1/gmail/connect); must be registered on the OAuth client.
    google_oauth_redirect_uri: str = "http://localhost:3000/settings/gmail/callback"
    # The Workspace domain outreach is sent from; the connected account + `profile.from_email`
    # must belong to it. Empty = skip the check (self-hosted / testing).
    gmail_sending_domain: str = ""
    gmail_http_timeout: float = 30.0
    # Fernet key (urlsafe base64, 32 bytes) used to encrypt `oauth_tokens` at rest.
    token_encryption_key: str | None = None

    # -- Notifications (M9, ADR-031) --------------------------------------
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    discord_webhook_url: str | None = None
    # Address the "email" notification channel sends to (via the connected Gmail
    # account). Defaults to the operator's own inbox at runtime if unset.
    notify_email_to: str | None = None
    notify_http_timeout: float = 15.0

    # -- Outreach / resumes (M5) --------------------------------------------
    # Where uploaded resume files are stored. Local dir for self-hosted; a
    # Supabase Storage bucket URI once provisioned (ADR-006). The DB row keeps the
    # object key; this only says where the bytes live.
    resume_storage_dir: str = "./var/resumes"

    # -- Discovery / crawling (M2) --------------------------------------------
    discovery_user_agent: str = (
        "AIInternshipHunter/0.1 (+https://github.com/shourya-tiwari/AI-Internship-Hunter)"
    )
    discovery_http_timeout: float = 20.0
    discovery_max_concurrency: int = 8
    discovery_per_host_min_interval: float = 1.0
    discovery_max_retries: int = 3
    discovery_respect_robots: bool = True

    # -- API rate limiting (M11) ----------------------------------------------
    # In-process sliding-window limiter keyed by bearer token (or client IP).
    # Generous for a single operator + n8n; trips only on a runaway loop.
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = 240
    rate_limit_burst: int = 40

    # -- Health / readiness -----------------------------------------------------
    # Which dependencies must be healthy for ``/health/ready`` to report ready.
    # M0 only hard-requires the database; M11 tightens this (ROADMAP.md).
    readiness_checks: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["database"])

    # -- CORS -------------------------------------------------------------------
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    @field_validator("cors_origins", "readiness_checks", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Allow comma-separated strings in env vars (``a,b,c``) as well as JSON lists."""
        if isinstance(value, str) and not value.strip().startswith("["):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def effective_test_database_url(self) -> str:
        if self.test_database_url:
            return self.test_database_url
        if "?" in self.database_url:
            base, _, query = self.database_url.partition("?")
            return f"{base}_test?{query}"
        return f"{self.database_url}_test"

    @property
    def is_supabase_auth(self) -> bool:
        return self.auth_mode == "supabase"

    @property
    def llm_offline(self) -> bool:
        """No real provider is usable - fall back to the deterministic echo LLM."""
        return self.ai_offline or not (self.openai_api_key or self.openrouter_api_key)


@lru_cache
def get_settings() -> Settings:
    """Return the cached :class:`Settings` instance."""
    return Settings()
