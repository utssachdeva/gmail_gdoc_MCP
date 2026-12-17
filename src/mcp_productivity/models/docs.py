"""Pydantic models for append_to_google_doc."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AppendDocInput(BaseModel):
    document: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1, max_length=100_000)
    heading: str | None = None
    add_timestamp: bool = False
    separator: Literal["none", "newline", "horizontal_rule"] = "newline"
    dry_run: bool = False

    @field_validator("document", "content")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("heading", mode="before")
    @classmethod
    def _empty_heading(cls, v: object) -> object:
        if v is None:
            return None
        s = str(v).strip()
        return s or None


class AppendDocResult(BaseModel):
    status: Literal["appended"] = "appended"
    document_id: str
    document_title: str
    document_url: str
    characters_appended: int
    appended_at: str


class AppendDocPreview(BaseModel):
    status: Literal["preview"] = "preview"
    document_id: str
    document_title: str
    document_url: str
    characters_to_append: int
    content_preview: str
    would_append: bool = True
