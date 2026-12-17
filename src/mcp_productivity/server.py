"""MCP server: tool registration and transports."""

from __future__ import annotations

import hmac
import logging
from typing import Any, Literal

import uvicorn
from mcp.server import MCPServer
from mcp_types import CallToolResult, ToolAnnotations
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from mcp_productivity.config import Settings, get_settings
from mcp_productivity.token_store import bootstrap_token_file
from mcp_productivity.tools.append_doc import run_append_to_google_doc
from mcp_productivity.tools.send_email import run_send_email

logger = logging.getLogger(__name__)

WRITE_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=False,
    destructiveHint=False,
    idempotentHint=False,
    openWorldHint=True,
)

SEND_EMAIL_DESCRIPTION = (
    "Sends an email from the authenticated Gmail account. "
    "Use only when the user has clearly asked for an email to be sent. "
    "Returns the sent message ID."
)

APPEND_DOC_DESCRIPTION = (
    "Appends text to the end of an existing Google Doc. "
    "Never overwrites or deletes existing content. "
    "Accepts a document ID or a full Google Docs URL."
)


def create_server(settings: Settings | None = None) -> MCPServer:
    cfg = settings or get_settings()
    server = MCPServer(
        name="productivity",
        instructions=(
            "Universal Productivity MCP Server. "
            "Tools: send_email, append_to_google_doc. "
            "Prefer dry_run=true to preview before side effects when unsure."
        ),
    )

    @server.tool(
        name="send_email",
        description=SEND_EMAIL_DESCRIPTION,
        annotations=WRITE_ANNOTATIONS,
    )
    async def send_email(
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_format: Literal["text", "html"] = "text",
        reply_to: str | None = None,
        dry_run: bool = False,
    ) -> CallToolResult:
        args: dict[str, Any] = {
            "to": to,
            "subject": subject,
            "body": body,
            "cc": cc or [],
            "bcc": bcc or [],
            "body_format": body_format,
            "reply_to": reply_to,
            "dry_run": dry_run,
        }
        return run_send_email(args, settings=cfg, client_id=_client_id(cfg))

    @server.tool(
        name="append_to_google_doc",
        description=APPEND_DOC_DESCRIPTION,
        annotations=WRITE_ANNOTATIONS,
    )
    async def append_to_google_doc(
        document: str,
        content: str,
        heading: str | None = None,
        add_timestamp: bool = False,
        separator: Literal["none", "newline", "horizontal_rule"] = "newline",
        dry_run: bool = False,
    ) -> CallToolResult:
        args: dict[str, Any] = {
            "document": document,
            "content": content,
            "heading": heading,
            "add_timestamp": add_timestamp,
            "separator": separator,
            "dry_run": dry_run,
        }
        return run_append_to_google_doc(args, settings=cfg, client_id=_client_id(cfg))

    @server.custom_route("/health", methods=["GET"])
    async def health(_request: Request) -> Response:
        return JSONResponse({"status": "ok"})

    return server


def _client_id(settings: Settings) -> str:
    return "http" if settings.mcp_transport == "http" else "stdio"


class BearerAuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: Any, api_key: str) -> None:
        super().__init__(app)
        self._api_key = api_key

    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        path = request.url.path
        if path == "/health" or path.endswith("/health"):
            return await call_next(request)
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        token = auth[7:].strip()
        if not hmac.compare_digest(token, self._api_key):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)


class StatelessMCPApp:
    """Builds a fresh stateless Streamable HTTP app per request.

    Serverless runtimes may skip ASGI lifespan events and freeze the event loop
    between invocations, so the SDK session manager (whose ``run()`` is
    single-use) is started and stopped inside each request. Rate limits and
    credentials live at module level and are shared per warm instance.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    await send({"type": "lifespan.shutdown.complete"})
                    return

        mcp_app = create_server(self._settings).streamable_http_app(
            streamable_http_path="/mcp",
            stateless_http=True,
            json_response=True,
            host=self._settings.host,
        )
        async with mcp_app.router.lifespan_context(mcp_app):
            await mcp_app(scope, receive, send)


def create_http_app(settings: Settings | None = None) -> ASGIApp:
    cfg = settings or get_settings()
    if not cfg.mcp_api_key:
        raise RuntimeError(
            "MCP_API_KEY is required for HTTP mode. Refusing to start an open proxy."
        )
    bootstrap_token_file(cfg)

    app: ASGIApp = BearerAuthMiddleware(StatelessMCPApp(cfg), api_key=cfg.mcp_api_key)
    origins = cfg.cors_origin_list()
    if origins:
        app = CORSMiddleware(
            app,
            allow_origins=origins,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    return app


def run_stdio(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    server = create_server(cfg)
    server.run(transport="stdio")


def run_http(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    if not cfg.mcp_api_key:
        raise SystemExit(
            "MCP_API_KEY is required for HTTP mode. Refusing to start an open proxy."
        )

    app = create_http_app(cfg)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level=cfg.log_level.lower())
