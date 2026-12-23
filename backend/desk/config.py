"""All settings come from environment variables (a local .env file in development,
Railway variables in production). Secrets are SecretStr so they never print."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # Postgres (source of truth)
    database_url: str = "postgresql+psycopg://desk:desk@127.0.0.1:5433/desk"

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        """Railway gives postgresql://...; SQLAlchemy needs the psycopg 3 driver named."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix) :]
        return v

    # Qdrant (vectors). The backend uses only the read-only key; jobs use the admin key.
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_read_only_api_key: SecretStr | None = None

    # Cloudflare Workers AI (embeddings)
    cloudflare_account_id: str | None = None
    cloudflare_api_token: SecretStr | None = None
    embedding_model: str = "@cf/baai/bge-m3"
    embedding_dim: int = 1024  # confirmed in phase 0 (5 Dec 2026)

    # Groq (agents)
    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model_large: str = "openai/gpt-oss-120b"
    groq_model_small: str = "openai/gpt-oss-20b"

    # Google Gemini (reviewer agent)
    gemini_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_model: str = "gemini-3.8-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = 15.0  # per attempt, so a stuck call falls back quickly

    # MCP server (Google Docs and Gmail, phase 4)
    mcp_url: str | None = None
    mcp_auth_token: SecretStr | None = None
    pulse_doc_id: str | None = None  # the Google Doc the weekly pulse is appended to
    pulse_email_to: str | None = None  # who the pulse email draft is addressed to

    # Weekly loop (architecture.md 10.3 rule 3, phase 4)
    weekly_min_words: int = 5
    weekly_clusters_max: int = 18
    weekly_samples_per_cluster: int = 10
    weekly_call_gap_seconds: float = 60.0  # keeps each minute under 120b's 8,000-token limit
    pulse_max_words: int = 250
    explainer_max_bullets: int = 6
    repeat_threshold: int = 5  # a question asked this many times in a week reaches the pulse

    # Staff area and chat access
    staff_password: SecretStr | None = None
    staff_token_secret: SecretStr | None = None
    staff_token_hours: int = 12
    # Staff sign-in (phase 8): "password" (one shared password, the fallback) or "cloudflare"
    # (Cloudflare Access with a one-time PIN by email; the backend verifies Access's signed token
    # and uses the email). In "cloudflare" mode the password and its tokens are not accepted.
    staff_auth: str = "password"
    cf_access_team_domain: str = ""  # e.g. https://capstone-desk.cloudflareaccess.com
    cf_access_aud: str = ""  # the Access application's Audience (AUD) tag
    # Optional (phase 8): keep Cloudflare's "Allowed staff" policy in step with the Team page, so a
    # person is added or removed in one place. Off unless both are set. The token needs only
    # "Access: Apps and Policies: Edit" on this account.
    cf_access_api_token: SecretStr | None = None
    cf_access_policy_id: str = ""
    # The owner is always an admin, so the team can never be locked out. Everyone else is on the
    # Team page (staff_members table), with the role viewer, approver or admin.
    staff_owner: str = ""
    chat_public: bool = True  # Ask the Agent is public (decided 4 Dec 2026)
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    http_timeout_seconds: float = 30.0

    # Chat guard (edge cases IN-02 to IN-04; starting values)
    chat_max_chars: int = 1000
    chat_per_minute: int = 8
    chat_per_day: int = 60
    # At most this many questions are answered at the same time; more get a polite "busy,
    # try again" at once. Per-visitor limits don't stop a burst from many addresses using up
    # the Groq quota (found in phase 5, added in phase 8).
    chat_max_concurrent: int = 4
    repeat_window_seconds: int = 60
    login_per_minute: int = 5

    # Agentic RAG (architecture.md 7.4 and 11.1; thresholds from phase 2 tests)
    help_score_threshold: float = 0.55
    canonical_score_threshold: float = 0.85  # trusted answers are reused word for word: strict
    explainer_score_threshold: float = 0.60  # explainers are evidence that still passes the evidence check
    question_group_threshold: float = 0.85
    question_budget_seconds: float = 30.0
    groq_timeout_seconds: float = 20.0
    max_retry_after_seconds: float = 8.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
