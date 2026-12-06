"""All settings come from environment variables (a local .env file in development,
Railway variables in production). Secrets are SecretStr so they never print."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # Postgres (source of truth)
    database_url: str = "postgresql+psycopg://desk:desk@127.0.0.1:5433/desk"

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

    # Staff area and chat access
    staff_password: SecretStr | None = None
    staff_token_secret: SecretStr | None = None
    staff_token_hours: int = 12
    chat_public: bool = True  # Ask the Agent is public (decided 4 Dec 2026)
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    http_timeout_seconds: float = 30.0

    # Chat guard (edge cases IN-02 to IN-04; starting values)
    chat_max_chars: int = 1000
    chat_per_minute: int = 8
    chat_per_day: int = 60
    repeat_window_seconds: int = 60
    login_per_minute: int = 5

    # Agentic RAG (architecture.md 7.4 and 11.1; thresholds from phase 2 tests)
    help_score_threshold: float = 0.55
    canonical_score_threshold: float = 0.85
    question_group_threshold: float = 0.85
    question_budget_seconds: float = 30.0
    groq_timeout_seconds: float = 20.0
    max_retry_after_seconds: float = 8.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
