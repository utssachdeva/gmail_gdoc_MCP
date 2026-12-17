"""Google OAuth 2.0 consent, token refresh, and credential factory."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from mcp_productivity.config import Settings, get_settings
from mcp_productivity.errors import ErrorCode, ToolError
from mcp_productivity.token_store import TokenStore

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/documents",
]

_lock = threading.Lock()
_cached_email: str | None = None


def _client_config(settings: Settings) -> dict[str, Any]:
    if settings.google_client_secrets_file:
        path = Path(settings.google_client_secrets_file).expanduser()
        if not path.exists():
            raise ToolError(
                ErrorCode.AUTH_REQUIRED,
                f"GOOGLE_CLIENT_SECRETS_FILE not found: {path}",
            )
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)

    if settings.google_client_id and settings.google_client_secret:
        return {
            "installed": {
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": ["http://localhost"],
            }
        }

    raise ToolError(
        ErrorCode.AUTH_REQUIRED,
        "Google OAuth client is not configured.",
        hint="Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET, or GOOGLE_CLIENT_SECRETS_FILE.",
    )


def _credentials_from_blob(blob: dict[str, Any]) -> Credentials:
    return Credentials(
        token=blob.get("token"),
        refresh_token=blob.get("refresh_token"),
        token_uri=blob.get("token_uri", "https://oauth2.googleapis.com/token"),
        client_id=blob.get("client_id"),
        client_secret=blob.get("client_secret"),
        scopes=blob.get("scopes") or SCOPES,
    )


def _blob_from_credentials(creds: Credentials) -> dict[str, Any]:
    return {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes or SCOPES),
        "expiry": creds.expiry.isoformat() if creds.expiry else None,
        "email": _cached_email,
    }


def run_auth_flow(settings: Settings | None = None) -> str:
    """Interactive loopback OAuth; stores refresh token. Returns authenticated email."""
    global _cached_email
    cfg = settings or get_settings()
    store = TokenStore(cfg)
    client_config = _client_config(cfg)
    flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    email = _fetch_profile_email(creds)
    if not email and cfg.sender_email and cfg.sender_email.strip():
        email = cfg.sender_email.strip()
    _cached_email = email or None
    blob = _blob_from_credentials(creds)
    blob["email"] = email
    store.set(blob)
    return email


def _fetch_profile_email(creds: Credentials) -> str:
    try:
        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        profile = service.users().getProfile(userId="me").execute()
        return str(profile.get("emailAddress") or "")
    except Exception:  # noqa: BLE001 — profile is best-effort during auth
        logger.warning("profile_fetch_failed", extra={"event": "profile_fetch_failed"})
        return ""


def get_credentials(settings: Settings | None = None) -> Credentials:
    """Return valid credentials, refreshing under a process-wide lock if needed."""
    global _cached_email
    cfg = settings or get_settings()
    store = TokenStore(cfg)

    with _lock:
        blob = store.get()
        if not blob or not blob.get("refresh_token"):
            raise ToolError(
                ErrorCode.AUTH_REQUIRED,
                "No Google credentials found.",
                hint="Run `mcp-productivity auth` once to connect a Google account.",
            )

        if blob.get("email"):
            _cached_email = blob["email"]

        # Fill client id/secret from settings if missing in blob
        if not blob.get("client_id") or not blob.get("client_secret"):
            try:
                client = _client_config(cfg)
                installed = client.get("installed") or client.get("web") or {}
                blob.setdefault("client_id", installed.get("client_id"))
                blob.setdefault("client_secret", installed.get("client_secret"))
            except ToolError:
                pass

        creds = _credentials_from_blob(blob)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except RefreshError as exc:
                    raise ToolError(
                        ErrorCode.AUTH_REQUIRED,
                        "Google refresh token was revoked or is invalid.",
                        hint="Run `mcp-productivity auth` again.",
                    ) from exc
                except Exception as exc:  # noqa: BLE001
                    raise ToolError(
                        ErrorCode.UPSTREAM_ERROR,
                        f"Failed to refresh Google access token: {exc}",
                        retryable=True,
                    ) from exc
                updated = _blob_from_credentials(creds)
                updated["email"] = blob.get("email") or _cached_email
                store.set(updated)
            else:
                raise ToolError(
                    ErrorCode.AUTH_REQUIRED,
                    "Google credentials are invalid.",
                    hint="Run `mcp-productivity auth` again.",
                )
        return creds


def get_sender_email(settings: Settings | None = None) -> str:
    global _cached_email
    if _cached_email:
        return _cached_email
    cfg = settings or get_settings()

    # Prefer explicit config (required on Railway when getProfile lacks scope)
    if cfg.sender_email and cfg.sender_email.strip():
        _cached_email = cfg.sender_email.strip()
        return _cached_email

    blob = TokenStore(cfg).get() or {}
    if blob.get("email"):
        _cached_email = str(blob["email"])
        return _cached_email
    creds = get_credentials(cfg)
    email = _fetch_profile_email(creds)
    if email:
        _cached_email = email
        blob = TokenStore(cfg).get() or {}
        blob["email"] = email
        TokenStore(cfg).set(blob)
    if not email:
        raise ToolError(
            ErrorCode.AUTH_REQUIRED,
            "Could not determine authenticated Gmail address.",
            hint="Set SENDER_EMAIL to your Gmail address, or re-run auth after fixing profile access.",
        )
    return email
