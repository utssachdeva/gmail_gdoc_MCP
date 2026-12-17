"""Vercel Python Serverless Function entrypoint (ASGI)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from mcp_productivity.config import get_settings  # noqa: E402
from mcp_productivity.logging import setup_logging  # noqa: E402
from mcp_productivity.server import create_http_app  # noqa: E402

settings = get_settings()
settings.mcp_transport = "http"
setup_logging(settings.log_level)

app = create_http_app(settings)
