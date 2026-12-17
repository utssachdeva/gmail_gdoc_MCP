"""Retry helper for Google API calls."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import TypeVar

from googleapiclient.errors import HttpError

from mcp_productivity.errors import ErrorCode, ToolError

logger = logging.getLogger(__name__)

T = TypeVar("T")

_BACKOFF = (0.5, 1.0, 2.0)


def map_http_error(exc: HttpError, *, doc_context: bool = False) -> ToolError:
    status = getattr(exc.resp, "status", None) or 0
    reason = str(exc)
    if status == 404 or (doc_context and status == 400 and "not found" in reason.lower()):
        return ToolError(
            ErrorCode.DOC_NOT_FOUND,
            "Document not found or not shared with the authenticated account.",
            retryable=False,
        )
    if status in (401, 403):
        return ToolError(
            ErrorCode.PERMISSION_DENIED,
            f"Google API denied the request (HTTP {status}).",
            retryable=False,
        )
    if status == 429:
        return ToolError(
            ErrorCode.RATE_LIMITED,
            "Google API rate limit exceeded.",
            retryable=True,
        )
    if status >= 500:
        return ToolError(
            ErrorCode.UPSTREAM_ERROR,
            f"Google API upstream error (HTTP {status}).",
            retryable=True,
        )
    return ToolError(
        ErrorCode.UPSTREAM_ERROR,
        f"Google API error (HTTP {status}): {reason[:200]}",
        retryable=status >= 500,
    )


def with_retries(fn: Callable[[], T], *, doc_context: bool = False) -> T:
    last_error: Exception | None = None
    for attempt, delay in enumerate(_BACKOFF):
        try:
            return fn()
        except HttpError as exc:
            status = getattr(exc.resp, "status", None) or 0
            mapped = map_http_error(exc, doc_context=doc_context)
            if status in (400, 401, 403, 404) or not mapped.retryable:
                raise mapped from exc
            last_error = mapped
            retry_after = None
            try:
                retry_after = exc.resp.get("retry-after") if exc.resp else None
            except Exception:  # noqa: BLE001
                retry_after = None
            sleep_for = float(retry_after) if retry_after else delay
            logger.info(
                "google_retry",
                extra={
                    "event": "google_retry",
                    "status": status,
                    "attempt": attempt + 1,
                    "sleep_for": sleep_for,
                },
            )
            if attempt < len(_BACKOFF) - 1:
                time.sleep(sleep_for)
            else:
                raise mapped from exc
        except ToolError:
            raise
        except Exception as exc:  # noqa: BLE001 — network timeouts etc.
            last_error = ToolError(
                ErrorCode.UPSTREAM_ERROR,
                f"Google API request failed: {exc}",
                retryable=True,
            )
            logger.info(
                "google_retry",
                extra={"event": "google_retry", "attempt": attempt + 1, "message": str(exc)},
            )
            if attempt < len(_BACKOFF) - 1:
                time.sleep(delay)
            else:
                raise last_error from exc
    assert last_error is not None
    raise last_error
