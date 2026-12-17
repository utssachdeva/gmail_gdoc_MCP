#!/bin/sh
# Bootstrap encrypted Google token from TOKEN_BLOB_B64, then exec the server.
set -e

if [ -n "${TOKEN_BLOB_B64:-}" ] && [ -n "${GOOGLE_TOKEN_PATH:-}" ]; then
  token_dir=$(dirname "$GOOGLE_TOKEN_PATH")
  mkdir -p "$token_dir"
  # Decode only when the target is missing or FORCE_TOKEN_BOOTSTRAP=1
  if [ ! -f "$GOOGLE_TOKEN_PATH" ] || [ "${FORCE_TOKEN_BOOTSTRAP:-}" = "1" ]; then
    printf '%s' "$TOKEN_BLOB_B64" | base64 -d > "$GOOGLE_TOKEN_PATH"
    chmod 600 "$GOOGLE_TOKEN_PATH" 2>/dev/null || true
  fi
fi

# Prefer Railway/cloud PORT when the CLI was not given an explicit --port.
if [ -n "${PORT:-}" ]; then
  has_port=0
  for arg in "$@"; do
    if [ "$arg" = "--port" ]; then
      has_port=1
      break
    fi
  done
  if [ "$has_port" -eq 0 ]; then
    set -- "$@" --port "$PORT"
  fi
fi

exec "$@"
