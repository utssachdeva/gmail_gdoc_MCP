"""Google Docs append-only client."""

from __future__ import annotations

from datetime import UTC, datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from mcp_productivity.docs_id import document_url
from mcp_productivity.errors import ErrorCode, ToolError
from mcp_productivity.providers.retry import with_retries


def _end_index(doc: dict) -> int:
    body = doc.get("body") or {}
    content = body.get("content") or []
    if not content:
        return 1
    last = content[-1]
    end = int(last.get("endIndex") or 1)
    # Docs end-of-body sentinel: insert before the final newline index
    return max(1, end - 1)


def _build_append_text(
    *,
    content: str,
    heading: str | None,
    add_timestamp: bool,
    separator: str,
) -> tuple[str, int | None, int | None]:
    """Return (full_text, heading_start_offset, heading_end_offset) relative to insert index."""
    parts: list[str] = []
    if separator == "newline":
        parts.append("\n")
    elif separator == "horizontal_rule":
        parts.append("\n" + ("─" * 40) + "\n")
    # separator == "none": nothing

    heading_start: int | None = None
    heading_end: int | None = None
    if heading:
        heading_start = sum(len(p) for p in parts)
        parts.append(heading + "\n")
        heading_end = sum(len(p) for p in parts)

    if add_timestamp:
        ts = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        parts.append(f"{ts}\n")

    parts.append(content)
    return "".join(parts), heading_start, heading_end


class DocsClient:
    def __init__(self, credentials: Credentials) -> None:
        self._credentials = credentials

    def get_document(self, document_id: str) -> dict:
        service = build("docs", "v1", credentials=self._credentials, cache_discovery=False)

        def _call() -> dict:
            return service.documents().get(documentId=document_id).execute()

        return with_retries(_call, doc_context=True)

    def append(
        self,
        *,
        document_id: str,
        content: str,
        heading: str | None = None,
        add_timestamp: bool = False,
        separator: str = "newline",
    ) -> dict:
        service = build("docs", "v1", credentials=self._credentials, cache_discovery=False)

        def _get() -> dict:
            return service.documents().get(documentId=document_id).execute()

        doc = with_retries(_get, doc_context=True)
        title = str(doc.get("title") or "")
        insert_at = _end_index(doc)
        full_text, heading_start, heading_end = _build_append_text(
            content=content,
            heading=heading,
            add_timestamp=add_timestamp,
            separator=separator,
        )

        requests: list[dict] = [
            {
                "insertText": {
                    "location": {"index": insert_at},
                    "text": full_text,
                }
            }
        ]

        if heading is not None and heading_start is not None and heading_end is not None:
            # Style the heading range only
            start = insert_at + heading_start
            end = insert_at + heading_end
            requests.append(
                {
                    "updateParagraphStyle": {
                        "range": {"startIndex": start, "endIndex": end},
                        "paragraphStyle": {"namedStyleType": "HEADING_2"},
                        "fields": "namedStyleType",
                    }
                }
            )

        # Safety: never allow delete/replace ops
        for req in requests:
            if "deleteContentRange" in req or "replaceAllText" in req:
                raise ToolError(
                    ErrorCode.UPSTREAM_ERROR,
                    "Internal error: destructive Docs request blocked.",
                )

        def _update() -> dict:
            return (
                service.documents()
                .batchUpdate(documentId=document_id, body={"requests": requests})
                .execute()
            )

        with_retries(_update, doc_context=True)
        return {
            "document_id": document_id,
            "document_title": title,
            "document_url": document_url(document_id),
            "characters_appended": len(full_text),
            "appended_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        }

    def preview_meta(self, document_id: str) -> tuple[str, str]:
        doc = self.get_document(document_id)
        title = str(doc.get("title") or "")
        return title, document_url(document_id)
