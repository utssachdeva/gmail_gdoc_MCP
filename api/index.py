"""Vercel Python Serverless Function entrypoint (ASGI)."""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from starlette.types import ASGIApp, Receive, Scope, Send  # noqa: E402

from mcp_productivity.config import get_settings  # noqa: E402
from mcp_productivity.logging import setup_logging  # noqa: E402
from mcp_productivity.server import create_http_app  # noqa: E402

PATH_PARAM = "__path"


class RestoreRewrittenPath:
    """Vercel hands the function the rewrite destination (``/api/index.py``)
    as the request path; vercel.json carries the public path in ``__path``."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            params = parse_qsl(scope.get("query_string", b"").decode("latin-1"))
            original = [v for k, v in params if k == PATH_PARAM]
            if original and original[0].startswith("/"):
                rest = [(k, v) for k, v in params if k != PATH_PARAM]
                scope = {
                    **scope,
                    "path": original[0],
                    "raw_path": original[0].encode("utf-8"),
                    "query_string": urlencode(rest).encode("latin-1"),
                }
        await self._app(scope, receive, send)


settings = get_settings()
settings.mcp_transport = "http"
setup_logging(settings.log_level)

app = RestoreRewrittenPath(create_http_app(settings))
