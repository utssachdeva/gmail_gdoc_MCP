"""Token persistence via OS keyring or encrypted file."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import tempfile
from pathlib import Path
from typing import Any

import keyring
from cryptography.fernet import Fernet, InvalidToken

from mcp_productivity.config import Settings, get_settings
from mcp_productivity.errors import ErrorCode, ToolError

logger = logging.getLogger(__name__)

SERVICE_NAME = "mcp-productivity"
KEYRING_USER = "default"


def bootstrap_token_file(settings: Settings | None = None) -> Path | None:
    """Write the encrypted token from TOKEN_BLOB_B64 to GOOGLE_TOKEN_PATH.

    Serverless bundles are read-only, so when no path is configured the token
    goes to the system temp dir (``/tmp`` on Vercel). The blob stays encrypted.
    """
    cfg = settings or get_settings()
    if not cfg.token_blob_b64:
        return None
    if not cfg.google_token_path:
        cfg.google_token_path = str(Path(tempfile.gettempdir()) / "token.json")
    path = Path(cfg.google_token_path).expanduser()
    if path.exists() and not cfg.force_token_bootstrap:
        return path
    try:
        data = base64.b64decode(cfg.token_blob_b64.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        logger.warning(
            "token_bootstrap_invalid_b64",
            extra={"event": "token_bootstrap_invalid_b64", "message": str(exc)},
        )
        return None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    except OSError as exc:
        logger.warning(
            "token_bootstrap_failed",
            extra={"event": "token_bootstrap_failed", "message": str(exc)},
        )
        return None
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return path


class TokenStore:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def get(self) -> dict[str, Any] | None:
        raw = self._read_keyring()
        if raw is None:
            raw = self._read_file()
        if not raw:
            return None
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            logger.warning("token_store_corrupt", extra={"event": "token_store_corrupt"})
        return None

    def set(self, blob: dict[str, Any]) -> None:
        payload = json.dumps(blob)
        keyring_ok = self._write_keyring(payload)
        path = self._file_path()
        if path is not None or not keyring_ok:
            target = path or (self.settings.data_dir() / "token.enc")
            self._write_file_to(target, payload)

    def _file_path(self) -> Path | None:
        if self.settings.google_token_path:
            return Path(self.settings.google_token_path).expanduser()
        default = self.settings.data_dir() / "token.enc"
        return default if default.exists() else None

    def _read_keyring(self) -> str | None:
        try:
            return keyring.get_password(SERVICE_NAME, KEYRING_USER)
        except Exception as exc:  # noqa: BLE001
            logger.info(
                "keyring_unavailable",
                extra={"event": "keyring_unavailable", "message": str(exc)},
            )
            return None

    def _write_keyring(self, payload: str) -> bool:
        try:
            keyring.set_password(SERVICE_NAME, KEYRING_USER, payload)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.info(
                "keyring_write_failed",
                extra={"event": "keyring_write_failed", "message": str(exc)},
            )
            return False

    def _fernet(self) -> Fernet:
        key = self.settings.token_encryption_key
        if not key:
            raise ToolError(
                ErrorCode.AUTH_REQUIRED,
                "TOKEN_ENCRYPTION_KEY is required for file-based token storage.",
                hint=(
                    "Set TOKEN_ENCRYPTION_KEY (Fernet key) or rely on OS keyring. "
                    'Generate: python -c "from cryptography.fernet import Fernet; '
                    'print(Fernet.generate_key().decode())"'
                ),
            )
        try:
            return Fernet(key.encode("utf-8") if isinstance(key, str) else key)
        except Exception as exc:  # noqa: BLE001
            raise ToolError(
                ErrorCode.AUTH_REQUIRED,
                f"Invalid TOKEN_ENCRYPTION_KEY: {exc}",
            ) from exc

    def _read_file(self) -> str | None:
        path = self._file_path()
        if path is None and not self.settings.google_token_path:
            candidate = self.settings.data_dir() / "token.enc"
            path = candidate if candidate.exists() else None
        if path is None or not path.exists():
            return None
        data = path.read_bytes()
        try:
            return self._fernet().decrypt(data).decode("utf-8")
        except (InvalidToken, ToolError, ValueError) as exc:
            logger.warning(
                "token_decrypt_failed",
                extra={"event": "token_decrypt_failed", "message": str(exc)},
            )
            return None

    def _write_file_to(self, path: Path, payload: str) -> None:
        if not self.settings.token_encryption_key:
            raise ToolError(
                ErrorCode.AUTH_REQUIRED,
                "Refusing to write plaintext tokens. Set TOKEN_ENCRYPTION_KEY.",
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        encrypted = self._fernet().encrypt(payload.encode("utf-8"))
        path.write_bytes(encrypted)
        try:
            path.chmod(0o600)
        except OSError:
            pass
