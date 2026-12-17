"""Recipient and document allow/block policy."""

from __future__ import annotations

from mcp_productivity.config import Settings
from mcp_productivity.errors import ErrorCode, ToolError


def _domain(email: str) -> str:
    parts = email.rsplit("@", 1)
    return parts[1].lower() if len(parts) == 2 else ""


def check_recipients(
    *,
    to: list[str],
    cc: list[str],
    bcc: list[str],
    settings: Settings,
) -> None:
    blocked = settings.blocked_recipient_set()
    allowed_domains = settings.allowed_domain_set()
    all_recipients = list(to) + list(cc) + list(bcc)

    for addr in all_recipients:
        lower = addr.lower()
        if lower in blocked:
            raise ToolError(
                ErrorCode.RECIPIENT_BLOCKED,
                f"Recipient {addr} is blocked by server policy.",
                hint="Remove the blocked address or update BLOCKED_RECIPIENTS.",
            )
        if allowed_domains is not None:
            dom = _domain(lower)
            if dom not in allowed_domains:
                raise ToolError(
                    ErrorCode.RECIPIENT_BLOCKED,
                    f"Recipient {addr} is outside ALLOWED_RECIPIENT_DOMAINS.",
                    hint="Use an allowed domain or update ALLOWED_RECIPIENT_DOMAINS.",
                )


def check_document_allowed(document_id: str, settings: Settings) -> None:
    allowed = settings.allowed_doc_id_set()
    if allowed is None:
        return
    if document_id not in allowed:
        raise ToolError(
            ErrorCode.PERMISSION_DENIED,
            f"Document {document_id} is not in ALLOWED_DOC_IDS.",
            hint="Ask the operator to add this document ID to ALLOWED_DOC_IDS.",
        )
