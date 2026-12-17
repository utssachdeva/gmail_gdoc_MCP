"""SENDER_EMAIL resolves without Gmail getProfile."""

from __future__ import annotations

from mcp_productivity.config import Settings
from mcp_productivity.google_auth import get_sender_email


def test_sender_email_env_preferred(monkeypatch) -> None:
    monkeypatch.setattr("mcp_productivity.google_auth._cached_email", None)
    cfg = Settings(
        sender_email="me@example.com",
        google_token_path=None,
        token_encryption_key=None,
    )
    assert get_sender_email(cfg) == "me@example.com"
