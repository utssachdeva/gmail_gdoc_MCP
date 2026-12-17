"""Append-only audit JSONL (hashes only — no bodies or tokens)."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mcp_productivity.config import Settings, get_settings

logger = logging.getLogger(__name__)


def hash_target(value: str) -> str:
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return f"sha256:{digest}"


def recipients_target_hash(to: list[str], cc: list[str], bcc: list[str]) -> str:
    joined = ",".join(sorted({*to, *cc, *bcc}))
    return hash_target(joined)


def write_audit(
    *,
    tool: str,
    target_hash: str,
    status: str,
    error_code: str | None = None,
    dry_run: bool = False,
    client_id: str = "unknown",
    settings: Settings | None = None,
) -> None:
    cfg = settings or get_settings()
    record: dict[str, Any] = {
        "ts": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "tool": tool,
        "client_id": client_id,
        "target_hash": target_hash,
        "status": status,
        "error_code": error_code,
        "dry_run": dry_run,
    }
    try:
        path = cfg.resolved_audit_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as exc:
        logger.warning("audit_write_failed", extra={"event": "audit_write_failed", "message": str(exc)})
