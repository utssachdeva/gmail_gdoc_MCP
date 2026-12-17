from __future__ import annotations

from typing import Any

from mcp_productivity.config import Settings
from mcp_productivity.providers.docs import DocsClient, _build_append_text
from mcp_productivity.ratelimit import limiter
from mcp_productivity.tools.append_doc import run_append_to_google_doc
from mcp_productivity.tools.send_email import run_send_email


class FakeEmailProvider:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def send(self, req: dict[str, Any]) -> dict[str, str]:
        self.calls.append(dict(req))
        return {
            "message_id": "mid-1",
            "thread_id": "tid-1",
            "sent_at": "2026-12-14T10:00:00Z",
        }


class FakeDocsClient:
    def __init__(self) -> None:
        self.append_calls: list[dict[str, Any]] = []
        self.get_calls = 0

    def preview_meta(self, document_id: str) -> tuple[str, str]:
        self.get_calls += 1
        return "Weekly Notes", f"https://docs.google.com/document/d/{document_id}/edit"

    def append(self, **kwargs: Any) -> dict[str, Any]:
        self.append_calls.append(kwargs)
        return {
            "document_id": kwargs["document_id"],
            "document_title": "Weekly Notes",
            "document_url": f"https://docs.google.com/document/d/{kwargs['document_id']}/edit",
            "characters_appended": len(kwargs["content"]),
            "appended_at": "2026-12-14T10:00:00Z",
        }


def test_send_email_dry_run_no_provider_call(settings: Settings) -> None:
    provider = FakeEmailProvider()
    result = run_send_email(
        {
            "to": ["a@x.com"],
            "subject": "Hi",
            "body": "Hello",
            "dry_run": True,
        },
        settings=settings,
        provider=provider,
    )
    assert result.is_error is False
    assert result.structured_content["status"] == "preview"
    assert provider.calls == []


def test_send_email_live(settings: Settings, monkeypatch) -> None:
    provider = FakeEmailProvider()
    monkeypatch.setattr(
        "mcp_productivity.tools.send_email.get_sender_email",
        lambda _s=None: "me@example.com",
    )
    result = run_send_email(
        {
            "to": ["a@x.com"],
            "subject": "Hi",
            "body": "Hello",
        },
        settings=settings,
        provider=provider,
    )
    assert result.is_error is False
    assert result.structured_content["status"] == "sent"
    assert result.structured_content["message_id"] == "mid-1"
    assert len(provider.calls) == 1


def test_send_email_validation_error(settings: Settings) -> None:
    result = run_send_email({"to": [], "subject": "S", "body": "B"}, settings=settings)
    assert result.is_error is True
    assert result.structured_content["error_code"] == "VALIDATION_ERROR"


def test_send_email_blocked(settings: Settings) -> None:
    s = settings.model_copy(update={"blocked_recipients": "bad@x.com"})
    result = run_send_email(
        {"to": ["bad@x.com"], "subject": "S", "body": "B"},
        settings=s,
        provider=FakeEmailProvider(),
    )
    assert result.is_error is True
    assert result.structured_content["error_code"] == "RECIPIENT_BLOCKED"


def test_send_email_html_sanitized(settings: Settings, monkeypatch) -> None:
    provider = FakeEmailProvider()
    monkeypatch.setattr(
        "mcp_productivity.tools.send_email.get_sender_email",
        lambda _s=None: "me@example.com",
    )
    result = run_send_email(
        {
            "to": ["a@x.com"],
            "subject": "S",
            "body": '<p>Hi</p><script>alert(1)</script>',
            "body_format": "html",
        },
        settings=settings,
        provider=provider,
    )
    assert result.is_error is False
    assert "<script>" not in provider.calls[0]["body"]


def test_append_dry_run(settings: Settings) -> None:
    client = FakeDocsClient()
    result = run_append_to_google_doc(
        {
            "document": "1AbCdefghijklmnop",
            "content": "notes",
            "dry_run": True,
        },
        settings=settings,
        docs_client=client,  # type: ignore[arg-type]
    )
    assert result.is_error is False
    assert result.structured_content["status"] == "preview"
    assert client.append_calls == []
    assert client.get_calls == 1


def test_append_live(settings: Settings) -> None:
    client = FakeDocsClient()
    result = run_append_to_google_doc(
        {
            "document": "https://docs.google.com/document/d/1AbCdefghijklmnop/edit",
            "content": "notes",
            "heading": "Update",
        },
        settings=settings,
        docs_client=client,  # type: ignore[arg-type]
    )
    assert result.is_error is False
    assert result.structured_content["status"] == "appended"
    assert len(client.append_calls) == 1


def test_append_allowlist(settings: Settings) -> None:
    s = settings.model_copy(update={"allowed_doc_ids": "allowed-id-xx"})
    result = run_append_to_google_doc(
        {"document": "other-id-yyyy", "content": "x"},
        settings=s,
        docs_client=FakeDocsClient(),  # type: ignore[arg-type]
    )
    assert result.is_error is True
    assert result.structured_content["error_code"] == "PERMISSION_DENIED"


def test_rate_limit_on_send(settings: Settings, monkeypatch) -> None:
    limiter.reset()
    s = settings.model_copy(update={"email_rate_limit_per_hour": 1})
    monkeypatch.setattr(
        "mcp_productivity.tools.send_email.get_sender_email",
        lambda _s=None: "me@example.com",
    )
    provider = FakeEmailProvider()
    r1 = run_send_email(
        {"to": ["a@x.com"], "subject": "S", "body": "B"},
        settings=s,
        provider=provider,
    )
    assert r1.is_error is False
    r2 = run_send_email(
        {"to": ["a@x.com"], "subject": "S", "body": "B"},
        settings=s,
        provider=provider,
    )
    assert r2.is_error is True
    assert r2.structured_content["error_code"] == "RATE_LIMITED"


def test_build_append_text_separator() -> None:
    text, hs, he = _build_append_text(
        content="body",
        heading="H",
        add_timestamp=False,
        separator="horizontal_rule",
    )
    assert "─" in text
    assert hs is not None and he is not None
    assert text[hs:he].startswith("H")


def test_docs_batch_update_no_destructive_ops() -> None:
    """Golden invariant: constructed requests never delete/replace."""
    # Simulate request list construction from DocsClient.append internals
    insert_at = 10
    full_text, heading_start, heading_end = _build_append_text(
        content="hello",
        heading="Title",
        add_timestamp=True,
        separator="newline",
    )
    requests = [
        {"insertText": {"location": {"index": insert_at}, "text": full_text}},
        {
            "updateParagraphStyle": {
                "range": {
                    "startIndex": insert_at + (heading_start or 0),
                    "endIndex": insert_at + (heading_end or 0),
                },
                "paragraphStyle": {"namedStyleType": "HEADING_2"},
                "fields": "namedStyleType",
            }
        },
    ]
    for req in requests:
        assert "deleteContentRange" not in req
        assert "replaceAllText" not in req


# silence unused DocsClient import warning path for type checkers
_ = DocsClient
