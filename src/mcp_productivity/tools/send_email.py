"""send_email tool orchestration."""

from __future__ import annotations

import logging
import time
from typing import Any

from pydantic import ValidationError

from mcp_productivity.audit import recipients_target_hash, write_audit
from mcp_productivity.config import Settings, get_settings
from mcp_productivity.errors import (
    ErrorCode,
    ToolError,
    error_result,
    success_result,
    validation_error_from_exception,
)
from mcp_productivity.google_auth import get_credentials, get_sender_email
from mcp_productivity.models.email import Recipients, SendEmailInput, SendEmailPreview, SendEmailResult
from mcp_productivity.policy import check_recipients
from mcp_productivity.providers.email_base import EmailProvider, EmailSendRequest
from mcp_productivity.providers.gmail import GmailProvider
from mcp_productivity.ratelimit import limiter
from mcp_productivity.sanitize import sanitize_html
from mcp_types import CallToolResult

logger = logging.getLogger(__name__)


def run_send_email(
    arguments: dict[str, Any],
    *,
    settings: Settings | None = None,
    provider: EmailProvider | None = None,
    client_id: str = "unknown",
) -> CallToolResult:
    cfg = settings or get_settings()
    started = time.perf_counter()
    dry_run = bool(arguments.get("dry_run", False))
    target_hash = "sha256:unknown"

    try:
        try:
            data = SendEmailInput.model_validate(arguments)
        except ValidationError as exc:
            raise validation_error_from_exception(exc) from exc

        to = [str(e) for e in data.to]
        cc = [str(e) for e in data.cc]
        bcc = [str(e) for e in data.bcc]
        target_hash = recipients_target_hash(to, cc, bcc)

        body = data.body
        if data.body_format == "html":
            body = sanitize_html(body)

        check_recipients(to=to, cc=cc, bcc=bcc, settings=cfg)
        limiter.check("send_email", cfg.email_rate_limit_per_hour)

        recipients = Recipients(to=to, cc=cc, bcc=bcc)

        if data.dry_run:
            preview = SendEmailPreview(
                recipients=recipients,
                subject=data.subject,
                body_preview=body[:500],
                body_format=data.body_format,
            )
            write_audit(
                tool="send_email",
                target_hash=target_hash,
                status="preview",
                dry_run=True,
                client_id=client_id,
                settings=cfg,
            )
            result = success_result(preview.model_dump())
            _log_done(started, "preview", dry_run=True)
            return result

        email_provider = provider
        if email_provider is None:
            creds = get_credentials(cfg)
            email_provider = GmailProvider(creds)
        sender = get_sender_email(cfg)

        req: EmailSendRequest = {
            "to": to,
            "cc": cc,
            "bcc": bcc,
            "subject": data.subject,
            "body": body,
            "body_format": data.body_format,
            "reply_to": str(data.reply_to) if data.reply_to else None,
            "sender": sender,
        }
        sent = email_provider.send(req)
        payload = SendEmailResult(
            message_id=sent["message_id"],
            thread_id=sent["thread_id"],
            recipients=recipients,
            sent_at=sent["sent_at"],
        )
        write_audit(
            tool="send_email",
            target_hash=target_hash,
            status="sent",
            dry_run=False,
            client_id=client_id,
            settings=cfg,
        )
        result = success_result(payload.model_dump())
        _log_done(started, "sent", dry_run=False)
        return result

    except ToolError as err:
        write_audit(
            tool="send_email",
            target_hash=target_hash,
            status="error",
            error_code=err.error_code.value,
            dry_run=dry_run,
            client_id=client_id,
            settings=cfg,
        )
        _log_done(started, "error", dry_run=dry_run, error_code=err.error_code.value)
        return error_result(err)
    except Exception as exc:  # noqa: BLE001
        logger.exception("send_email_crash")
        err = ToolError(
            ErrorCode.UPSTREAM_ERROR,
            "Unexpected error while sending email.",
            retryable=True,
        )
        write_audit(
            tool="send_email",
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
            "tool": "send_email",
            "duration_ms": duration_ms,
            "status": status,
            "error_code": error_code,
            "dry_run": dry_run,
        },
    )
