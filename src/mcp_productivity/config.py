"""Application settings loaded from environment / .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    return Path.home() / ".mcp-productivity"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_client_secrets_file: str | None = None

    google_token_path: str | None = None
    token_encryption_key: str | None = None
    # Base64 of the encrypted token file; written to GOOGLE_TOKEN_PATH on cold start
    token_blob_b64: str | None = None
    force_token_bootstrap: bool = False
    # From address when Gmail getProfile is unavailable under gmail.send alone
    sender_email: str | None = None

    mcp_api_key: str | None = None
    mcp_transport: str = "stdio"
    port: int = 8080
    host: str = "0.0.0.0"
    cors_origins: str = ""

    allowed_recipient_domains: str = ""
    blocked_recipients: str = ""
    allowed_doc_ids: str = ""

    email_rate_limit_per_hour: int = Field(default=20, ge=1)
    doc_append_rate_limit_per_hour: int = Field(default=60, ge=1)

    audit_log_path: str | None = None
    log_level: str = "INFO"

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, v: str) -> str:
        return v.upper()

    def data_dir(self) -> Path:
        path = _default_data_dir()
        path.mkdir(parents=True, exist_ok=True)
        return path

    def resolved_audit_log_path(self) -> Path:
        if self.audit_log_path:
            return Path(self.audit_log_path).expanduser()
        return self.data_dir() / "audit.jsonl"

    def resolved_token_path(self) -> Path | None:
        if self.google_token_path:
            return Path(self.google_token_path).expanduser()
        return None

    def cors_origin_list(self) -> list[str]:
        if not self.cors_origins.strip():
            return []
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def allowed_domain_set(self) -> set[str] | None:
        raw = self.allowed_recipient_domains.strip()
        if not raw:
            return None
        return {d.strip().lower().lstrip("@") for d in raw.split(",") if d.strip()}

    def blocked_recipient_set(self) -> set[str]:
        raw = self.blocked_recipients.strip()
        if not raw:
            return set()
        return {e.strip().lower() for e in raw.split(",") if e.strip()}

    def allowed_doc_id_set(self) -> set[str] | None:
        raw = self.allowed_doc_ids.strip()
        if not raw:
            return None
        return {d.strip() for d in raw.split(",") if d.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()


def clear_settings_cache() -> None:
    get_settings.cache_clear()
