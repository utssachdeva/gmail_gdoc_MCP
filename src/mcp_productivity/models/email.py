"""Pydantic models for send_email."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


def _normalize_email(value: str) -> str:
    return value.strip().lower()


def _dedupe(emails: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for e in emails:
        if e not in seen:
            seen.add(e)
            out.append(e)
    return out


class SendEmailInput(BaseModel):
    to: list[EmailStr] = Field(..., min_length=1, max_length=20)
    cc: list[EmailStr] = Field(default_factory=list)
    bcc: list[EmailStr] = Field(default_factory=list)
    subject: str = Field(..., min_length=1, max_length=250)
    body: str = Field(..., min_length=1, max_length=50_000)
    body_format: Literal["text", "html"] = "text"
    reply_to: EmailStr | None = None
    dry_run: bool = False

    @field_validator("to", "cc", "bcc", mode="before")
    @classmethod
    def _strip_lists(cls, v: object) -> object:
        if v is None:
            return []
        if isinstance(v, str):
            return [_normalize_email(v)]
        if isinstance(v, list):
            return [_normalize_email(str(x)) for x in v]
        return v

    @field_validator("subject", "body")
    @classmethod
    def _strip_text(cls, v: str) -> str:
        return v.strip() if isinstance(v, str) else v

    @field_validator("reply_to", mode="before")
    @classmethod
    def _norm_reply(cls, v: object) -> object:
        if v is None or v == "":
            return None
        return _normalize_email(str(v))

    @model_validator(mode="after")
    def _cap_recipients_and_dedupe(self) -> SendEmailInput:
        self.to = _dedupe([str(e) for e in self.to])
        self.cc = _dedupe([str(e) for e in self.cc])
        self.bcc = _dedupe([str(e) for e in self.bcc])
        total = len(self.to) + len(self.cc) + len(self.bcc)
        if total > 20:
            raise ValueError(f"Maximum 20 total recipients allowed (got {total})")
        if not self.to:
            raise ValueError("At least one 'to' recipient is required")
        return self


class Recipients(BaseModel):
    to: list[str]
    cc: list[str]
    bcc: list[str]


class SendEmailResult(BaseModel):
    status: Literal["sent"] = "sent"
    message_id: str
    thread_id: str
    recipients: Recipients
    sent_at: str


class SendEmailPreview(BaseModel):
    status: Literal["preview"] = "preview"
    recipients: Recipients
    subject: str
    body_preview: str
    body_format: Literal["text", "html"]
    would_send: bool = True
