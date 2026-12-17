"""append_to_google_doc tool orchestration."""

from __future__ import annotations

import logging
import time
from typing import Any

from pydantic import ValidationError

from mcp_productivity.audit import hash_target, write_audit
from mcp_productivity.config import Settings, get_settings
from mcp_productivity.docs_id import extract_document_id
from mcp_productivity.errors import (
    ErrorCode,
    ToolError,
    error_result,
    success_result,
    validation_error_from_exception,
)
from mcp_productivity.google_auth import get_credentials
from mcp_productivity.models.docs import AppendDocInput, AppendDocPreview, AppendDocResult
from mcp_productivity.policy import check_document_allowed
from mcp_productivity.providers.docs import DocsClient, _build_append_text
from mcp_productivity.ratelimit import limiter
from mcp_types import CallToolResult

logger = logging.getLogger(__name__)


def run_append_to_google_doc(
    arguments: dict[str, Any],
    *,
    settings: Settings | None = None,
    docs_client: DocsClient | None = None,
    client_id: str = "unknown",
) -> CallToolResult:
    cfg = settings or get_settings()
    started = time.perf_counter()
    dry_run = bool(arguments.get("dry_run", False))
    target_hash = "sha256:unknown"

    try:
        try:
            data = AppendDocInput.model_validate(arguments)
        except ValidationError as exc:
            raise validation_error_from_exception(exc) from exc

        document_id = extract_document_id(data.document)
        target_hash = hash_target(document_id)
        check_document_allowed(document_id, cfg)
        limiter.check("append_to_google_doc", cfg.doc_append_rate_limit_per_hour)

        client = docs_client
        if client is None:
            creds = get_credentials(cfg)
            client = DocsClient(creds)

        if data.dry_run:
            title, url = client.preview_meta(document_id)
            full_text, _, _ = _build_append_text(
                content=data.content,
                heading=data.heading,
                add_timestamp=data.add_timestamp,
                separator=data.separator,
            )
            preview = AppendDocPreview(
                document_id=document_id,
                document_title=title,
                document_url=url,
                characters_to_append=len(full_text),
                content_preview=data.content[:500],
            )
            write_audit(
                tool="append_to_google_doc",
                target_hash=target_hash,
                status="preview",
                dry_run=True,
                client_id=client_id,
                settings=cfg,
            )
            result = success_result(preview.model_dump())
            _log_done(started, "preview", dry_run=True)
            return result

        appended = client.append(
            document_id=document_id,
            content=data.content,
            heading=data.heading,
            add_timestamp=data.add_timestamp,
            separator=data.separator,
        )
        payload = AppendDocResult(
            document_id=appended["document_id"],
            document_title=appended["document_title"],
            document_url=appended["document_url"],
            characters_appended=appended["characters_appended"],
            appended_at=appended["appended_at"],
        )
        write_audit(
            tool="append_to_google_doc",
            target_hash=target_hash,
            status="appended",
            dry_run=False,
            client_id=client_id,
            settings=cfg,
        )
        result = success_result(payload.model_dump())
        _log_done(started, "appended", dry_run=False)
        return result

    except ToolError as err:
        write_audit(
            tool="append_to_google_doc",
            target_hash=target_hash,
            status="error",
            error_code=err.error_code.value,
            dry_run=dry_run,
            client_id=client_id,
            settings=cfg,
        )
        _log_done(started, "error", dry_run=dry_run, error_code=err.error_code.value)
        return error_result(err)
    except Exception:
        logger.exception("append_doc_crash")
        err = ToolError(
            ErrorCode.UPSTREAM_ERROR,
            "Unexpected error while appending to Google Doc.",
            retryable=True,
        )
        write_audit(
            tool="append_to_google_doc",
            target_hash=target_hash,
            status="error",
            error_code=err.error_code.value,
            dry_run=dry_run,
            client_id=client_id,
            settings=cfg,
        )
        _log_done(started, "error", dry_run=dry_run, error_code=err.error_code.value)
        return error_result(err)


def _log_done(
    started: float,
    status: str,
    *,
    dry_run: bool,
    error_code: str | None = None,
) -> None:
    duration_ms = int((time.perf_counter() - started) * 1000)
    logger.info(
        "tool_call",
        extra={
            "event": "tool_call",
            "tool": "append_to_google_doc",
            "duration_ms": duration_ms,
            "status": status,
            "error_code": error_code,
            "dry_run": dry_run,
        },
    )
