# Universal Productivity MCP Server

Client-agnostic [Model Context Protocol](https://modelcontextprotocol.io) server that exposes two tools:

1. **`send_email`** — send mail via the Gmail API  
2. **`append_to_google_doc`** — append text to an existing Google Doc  

Works over **stdio** (Cursor, Claude Desktop) and **Streamable HTTP** (custom agents, remote hosts) with the same code path.

## Requirements

- Python 3.11+
- Google Cloud project with **Gmail API** and **Google Docs API** enabled
- OAuth Desktop / installed-app client ID & secret

## Quick start (≈15 minutes)

```bash
# 1. Clone and install
cd "MCP Server"
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -e ".[dev]"
copy .env.example .env   # or: cp .env.example .env
```

Edit `.env`:

```env
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
# Optional file store (recommended for IDE-spawned stdio processes):
GOOGLE_TOKEN_PATH=%USERPROFILE%\.mcp-productivity\token.enc
TOKEN_ENCRYPTION_KEY=   # python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

```bash
# 2. One-time Google consent
mcp-productivity auth

# 3. Verify help / run stdio
mcp-productivity --help
mcp-productivity --transport stdio
```

## Cursor / Claude Desktop (stdio)

```json
{
  "mcpServers": {
    "productivity": {
      "command": "python",
      "args": ["-m", "mcp_productivity", "--transport", "stdio"],
      "env": {
        "GOOGLE_CLIENT_ID": "your-client-id",
        "GOOGLE_CLIENT_SECRET": "your-client-secret",
        "GOOGLE_TOKEN_PATH": "C:\\Users\\YOU\\.mcp-productivity\\token.enc",
        "TOKEN_ENCRYPTION_KEY": "your-fernet-key"
      }
    }
  }
}
```

Use the absolute path to the interpreter inside your venv if `python` is ambiguous.

## Remote HTTP

```bash
set MCP_API_KEY=change-me
mcp-productivity --transport http --port 8080
```

Client config:

```json
{
  "mcpServers": {
    "productivity": {
      "url": "https://your-host.example.com/mcp",
      "headers": { "Authorization": "Bearer change-me" }
    }
  }
}
```

- MCP endpoint: `POST /mcp`  
- Health: `GET /health` (no API key)  
- Missing/wrong bearer → **401**

### Vercel

The repo deploys as a Python Serverless Function: `api/index.py` exposes the ASGI app, and `vercel.json` rewrites `/mcp` and `/health` to it. HTTP runs in stateless Streamable HTTP mode.

Set these env vars in Vercel (see [deploymentplan.md](./deploymentplan.md)):

```env
MCP_API_KEY=change-me
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...
GOOGLE_TOKEN_PATH=/tmp/token.json
TOKEN_ENCRYPTION_KEY=...
TOKEN_BLOB_B64=...   # base64 of the encrypted token.json from `mcp-productivity auth`
SENDER_EMAIL=you@gmail.com
```

## Tools

### `send_email`

| Field | Required | Notes |
|-------|----------|--------|
| `to` | yes | 1–20 emails |
| `cc` / `bcc` | no | total recipients ≤ 20 |
| `subject` | yes | 1–250 chars |
| `body` | yes | 1–50,000 chars |
| `body_format` | no | `text` (default) or `html` (sanitised) |
| `reply_to` | no | |
| `dry_run` | no | preview only |

### `append_to_google_doc`

| Field | Required | Notes |
|-------|----------|--------|
| `document` | yes | Doc ID or Docs URL |
| `content` | yes | 1–100,000 chars |
| `heading` | no | inserted as Heading 2 |
| `add_timestamp` | no | ISO-8601 UTC line |
| `separator` | no | `none` / `newline` / `horizontal_rule` |
| `dry_run` | no | preview only |

Errors return `isError: true` with:

```json
{
  "status": "error",
  "error_code": "VALIDATION_ERROR",
  "message": "...",
  "retryable": false,
  "hint": "..."
}
```

## Safety (env)

| Variable | Effect |
|----------|--------|
| `ALLOWED_RECIPIENT_DOMAINS` | Comma-separated domain allowlist |
| `BLOCKED_RECIPIENTS` | Comma-separated blocklist |
| `ALLOWED_DOC_IDS` | If set, only these docs may be appended |
| `EMAIL_RATE_LIMIT_PER_HOUR` | Default 20 |
| `DOC_APPEND_RATE_LIMIT_PER_HOUR` | Default 60 |

Audit log: append-only JSONL at `AUDIT_LOG_PATH` (hashes only — no bodies/tokens).

## Development

```bash
pytest tests/unit -q --cov=mcp_productivity --cov-report=term-missing
ruff check src tests
```

Live Google tests:

```bash
set RUN_GOOGLE_IT=1
pytest tests/integration -q
```

Protocol check: [MCP Inspector](https://github.com/modelcontextprotocol/inspector) against `--transport stdio`.

## Docs

- [problemStatement.md](./problemStatement.md) — requirements  
- [architecture.md](./architecture.md) — design  
- [implementation.md](./implementation.md) — build plan, edge cases, metrics  

## License

MIT
