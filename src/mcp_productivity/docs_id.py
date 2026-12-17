"""Extract a Google Docs document ID from a raw ID or URL."""

from __future__ import annotations

import re

from mcp_productivity.errors import ErrorCode, ToolError

_DOC_URL_RE = re.compile(
    r"https?://(?:www\.)?docs\.google\.com/document/d/([a-zA-Z0-9_-]+)",
    re.IGNORECASE,
)
_RAW_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{10,}$")

_REJECT_PATTERNS = (
    re.compile(r"docs\.google\.com/spreadsheets", re.I),
    re.compile(r"docs\.google\.com/presentation", re.I),
    re.compile(r"drive\.google\.com/drive", re.I),
    re.compile(r"drive\.google\.com/folders", re.I),
)


def extract_document_id(document: str) -> str:
    value = (document or "").strip()
    if not value:
        raise ToolError(
            ErrorCode.VALIDATION_ERROR,
            "document is required",
            hint="Pass a Google Docs ID or a docs.google.com/document/d/<id> URL.",
        )

    for pat in _REJECT_PATTERNS:
        if pat.search(value):
            raise ToolError(
                ErrorCode.VALIDATION_ERROR,
                "Only Google Docs URLs/IDs are supported (not Sheets, Slides, or Drive folders).",
            )

    match = _DOC_URL_RE.search(value)
    if match:
        return match.group(1)

    if _RAW_ID_RE.match(value) and "://" not in value and "/" not in value:
        return value

    raise ToolError(
        ErrorCode.VALIDATION_ERROR,
        f"Could not parse a Google Docs ID from: {value[:120]}",
        hint="Use a document ID or a URL like https://docs.google.com/document/d/<id>/edit",
    )


def document_url(document_id: str) -> str:
    return f"https://docs.google.com/document/d/{document_id}/edit"
