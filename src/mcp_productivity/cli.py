"""CLI entry: transport selection and OAuth auth."""

from __future__ import annotations

import argparse
import sys

from mcp_productivity.config import clear_settings_cache, get_settings
from mcp_productivity.logging import setup_logging


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcp-productivity",
        description="Universal Productivity MCP Server (send_email + append_to_google_doc)",
    )
    sub = parser.add_subparsers(dest="command")

    auth_p = sub.add_parser("auth", help="Run Google OAuth consent and store refresh token")
    auth_p.set_defaults(command="auth")

    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default=None,
        help="MCP transport (default: stdio, or MCP_TRANSPORT env)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="HTTP port (default: 8080 or PORT env)",
    )
    parser.add_argument(
        "--host",
        default=None,
        help="HTTP bind host (default: 0.0.0.0 or HOST env)",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    clear_settings_cache()
    settings = get_settings()
    setup_logging(settings.log_level)

    if args.command == "auth":
        from mcp_productivity.google_auth import run_auth_flow

        try:
            email = run_auth_flow(settings)
        except Exception as exc:  # noqa: BLE001 — CLI surface
            print(f"Auth failed: {exc}", file=sys.stderr)
            raise SystemExit(1) from exc
        print(f"Authenticated as {email or '(unknown)'}. Token stored.")
        return

    transport = args.transport or settings.mcp_transport or "stdio"
    if args.port is not None:
        settings.port = args.port
    if args.host is not None:
        settings.host = args.host
    settings.mcp_transport = transport

    if transport == "http":
        from mcp_productivity.server import run_http

        run_http(settings)
    else:
        from mcp_productivity.server import run_stdio

        run_stdio(settings)


if __name__ == "__main__":
    main()
