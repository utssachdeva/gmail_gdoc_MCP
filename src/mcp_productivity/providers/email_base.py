"""Email provider protocol — Gmail in v1; SMTP/Graph later."""

from __future__ import annotations

from typing import Literal, Protocol, TypedDict


class EmailSendRequest(TypedDict):
    to: list[str]
    cc: list[str]
    bcc: list[str]
    subject: str
    body: str
    body_format: Literal["text", "html"]
    reply_to: str | None
    sender: str


class EmailSendResult(TypedDict):
    message_id: str
    thread_id: str
    sent_at: str


class EmailProvider(Protocol):
    def send(self, req: EmailSendRequest) -> EmailSendResult: ...
