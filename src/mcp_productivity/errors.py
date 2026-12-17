"""Structured tool errors and MCP result helpers."""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Any

from mcp_types import CallToolResult, TextContent


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    DOC_NOT_FOUND = "DOC_NOT_FOUND"
    RECIPIENT_BLOCKED = "RECIPIENT_BLOCKED"
    RATE_LIMITED = "RATE_LIMITED"
    UPSTREAM_ERROR = "UPSTREAM_ERROR"


_RETRYABLE = {
    ErrorCode.RATE_LIMITED,
    ErrorCode.UPSTREAM_ERROR,
}


class ToolError(Exception):
    """Raised inside tool handlers; converted to a structured MCP error result."""

    def __init__(
        self,
        error_code: ErrorCode | str,
        message: str,
        *,
        hint: str | None = None,
        retryable: bool | None = None,
    ) -> None:
        self.error_code = ErrorCode(error_code)
        self.message = message
        self.hint = hint or _default_hint(self.error_code)
        self.retryable = _RETRYABLE.__contains__(self.error_code) if retryable is None else retryable
        super().__init__(message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": "error",
            "error_code": self.error_code.value,
            "message": self.message,
            "retryable": self.retryable,
            "hint": self.hint,
        }


def _default_hint(code: ErrorCode) -> str:
    return {
        ErrorCode.VALIDATION_ERROR: "Fix the input fields and retry.",
        ErrorCode.AUTH_REQUIRED: "Run `mcp-productivity auth` to connect a Google account.",
        ErrorCode.PERMISSION_DENIED: (
            "Confirm the Google account has access, or that the target is allowlisted."
        ),
        ErrorCode.DOC_NOT_FOUND: (
            "Ask the user to confirm the doc URL or share it with the connected Google account."
        ),
        ErrorCode.RECIPIENT_BLOCKED: "Use an allowed recipient or update BLOCKED_RECIPIENTS / ALLOWED_RECIPIENT_DOMAINS.",
        ErrorCode.RATE_LIMITED: "Wait and retry; the server or Google quota was exceeded.",
        ErrorCode.UPSTREAM_ERROR: "Retry later; Google APIs returned a transient failure.",
    }[code]


def success_result(payload: dict[str, Any]) -> CallToolResult:
    text = json.dumps(payload, ensure_ascii=False)
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=payload,
        is_error=False,
    )


def error_result(err: ToolError | dict[str, Any]) -> CallToolResult:
    payload = err.to_dict() if isinstance(err, ToolError) else err
    text = json.dumps(payload, ensure_ascii=False)
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=payload,
        is_error=True,
    )


def validation_error_from_exception(exc: Exception) -> ToolError:
    return ToolError(
        ErrorCode.VALIDATION_ERROR,
        str(exc),
        hint="Check required fields, types, and length limits.",
        retryable=False,
    )
