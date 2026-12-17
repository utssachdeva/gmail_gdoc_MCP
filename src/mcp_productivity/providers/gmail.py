"""Gmail API email provider."""

from __future__ import annotations

from datetime import UTC, datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from mcp_productivity.mime import build_raw_message
from mcp_productivity.providers.email_base import EmailSendRequest, EmailSendResult
from mcp_productivity.providers.retry import with_retries


class GmailProvider:
    def __init__(self, credentials: Credentials) -> None:
        self._credentials = credentials

    def send(self, req: EmailSendRequest) -> EmailSendResult:
        service = build("gmail", "v1", credentials=self._credentials, cache_discovery=False)
        raw = build_raw_message(
            sender=req["sender"],
            to=req["to"],
            cc=req["cc"],
            bcc=req["bcc"],
            subject=req["subject"],
            body=req["body"],
            body_format=req["body_format"],
            reply_to=req["reply_to"],
        )

        def _call() -> dict:
            return (
                service.users()
                .messages()
                .send(userId="me", body={"raw": raw})
                .execute()
            )

        result = with_retries(_call)
        return EmailSendResult(
            message_id=str(result.get("id") or ""),
            thread_id=str(result.get("threadId") or result.get("id") or ""),
            sent_at=datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        )
