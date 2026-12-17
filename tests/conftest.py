from __future__ import annotations

from pathlib import Path

import pytest

from mcp_productivity.config import Settings, clear_settings_cache
from mcp_productivity.ratelimit import limiter


@pytest.fixture(autouse=True)
def _reset_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("AUDIT_LOG_PATH", str(tmp_path / "audit.jsonl"))
    monkeypatch.delenv("ALLOWED_RECIPIENT_DOMAINS", raising=False)
    monkeypatch.delenv("BLOCKED_RECIPIENTS", raising=False)
    monkeypatch.delenv("ALLOWED_DOC_IDS", raising=False)
    monkeypatch.setenv("EMAIL_RATE_LIMIT_PER_HOUR", "1000")
    monkeypatch.setenv("DOC_APPEND_RATE_LIMIT_PER_HOUR", "1000")
    clear_settings_cache()
    limiter.reset()
    yield
    clear_settings_cache()
    limiter.reset()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    clear_settings_cache()
    return Settings(
        audit_log_path=str(tmp_path / "audit.jsonl"),
        email_rate_limit_per_hour=1000,
        doc_append_rate_limit_per_hour=1000,
    )
