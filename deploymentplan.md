# Deployment Plan: Vercel (HTTP MCP Server)

**Target:** Streamable HTTP mode of the Universal Productivity MCP Server  
**Why Vercel:** Zero-ops HTTPS deployment from GitHub, native Python ASGI support, built-in env/secrets management, and free Hobby tier without always-on container limits.  
**Out of scope:** stdio local clients, cross-instance shared rate limiting (v1.1 Redis/KV), MCP OAuth 2.1 (v1.1).

---

## 1. Goals

| # | Outcome |
|---|--------|
| D1 | Public `https://<project>.vercel.app/mcp` (or custom domain) serving stateless Streamable HTTP |
| D2 | `GET /health` returns `{ "status": "ok" }` without auth |
| D3 | All other routes require `Authorization: Bearer <MCP_API_KEY>` |
| D4 | Google send + Docs append work with the same encrypted refresh token used locally |
| D5 | Secrets never committed; token bootstrapped in `/tmp` from `TOKEN_BLOB_B64` on cold start |

---

## 2. Architecture on Vercel

```
MCP client (Cursor / Claude / custom agent)
        │  HTTPS + Bearer MCP_API_KEY
        ▼
Vercel Edge Network (TLS + routing via vercel.json)
        │
        ▼
Python Serverless Function (api/index.py → Starlette ASGI app)
  ├── POST /mcp     (Stateless Streamable HTTP)
  ├── GET  /health  (public)
  └── Google APIs via OAuth refresh token
        (bootstrapped from TOKEN_BLOB_B64 → /tmp/token.json)
```

**Trust model**

- Client → server: static bearer (`MCP_API_KEY`).
- Server → Google: refresh token from encrypted `GOOGLE_TOKEN_PATH` (`/tmp/token.json`) + `TOKEN_ENCRYPTION_KEY`.
- One Google account per deployment (ADR-2).

**Serverless caveats (v1)**

- **Stateless HTTP:** Run Streamable HTTP in stateless mode (`stateless_http=True`, `json_response=True`) so requests do not depend on in-memory session state across serverless invocations.
- **Ephemeral filesystem:** Vercel's deployment bundle is read-only; only `/tmp` is writable per instance.
- **Rate limits:** In-process rate limiting is best-effort per warm function instance (not shared globally across concurrent instances).

---

## 3. Pre-deploy checklist (local)

Complete these **before** importing the repo into Vercel.

### 3.1 Repo hygiene

- [ ] `Credentials.json` / `credentials.json`, `.env`, `token.json` are gitignored and **not** pushed.
- [ ] `vercel.json` and `api/index.py` are present and tested locally.

### 3.2 Vercel ASGI entrypoint & config

Vercel runs Python ASGI apps directly (no `Dockerfile`, no `uvicorn.run(...)`, no `$PORT` binding):

- Export a `create_http_app()` helper in `src/mcp_productivity/server.py` that:
  1. Bootstraps `/tmp/token.json` from `TOKEN_BLOB_B64` if `GOOGLE_TOKEN_PATH` does not exist yet.
  2. Builds the Starlette app with `stateless_http=True` (and `json_response=True`), `BearerAuthMiddleware`, optional `CORSMiddleware`, and `GET /health`.
- Expose `app = create_http_app()` in `api/index.py`.
- Route `/health` and `/mcp` to `/api/index.py` in `vercel.json`:

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "rewrites": [
    { "source": "/health", "destination": "/api/index.py" },
    { "source": "/mcp", "destination": "/api/index.py" }
  ]
}
```

- Ensure Vercel installs the package dependencies (via `pyproject.toml` or `requirements.txt` at repo root).

### 3.3 Google OAuth (local, once)

Interactive consent does **not** run inside Vercel. Do it locally:

```bash
# With .env pointing at Credentials.json + TOKEN_ENCRYPTION_KEY + GOOGLE_TOKEN_PATH
mcp-productivity auth
```

Confirm:

- Encrypted token file exists (e.g. `token.json`).
- Same `TOKEN_ENCRYPTION_KEY` will be set in Vercel (must match or decrypt fails).

### 3.4 Generate / collect secrets

| Secret | How |
|--------|-----|
| `MCP_API_KEY` | Long random string (e.g. `python -c "import secrets; print(secrets.token_urlsafe(32))"`) |
| `TOKEN_ENCRYPTION_KEY` | Same Fernet key used when creating `token.json` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | From Google Cloud OAuth client (do not ship the JSON file) |
| `TOKEN_BLOB_B64` | Base64 of local encrypted `token.json` |

Optional policy: `ALLOWED_RECIPIENT_DOMAINS`, `BLOCKED_RECIPIENTS`, `ALLOWED_DOC_IDS`, rate limits.

### 3.5 Sender email — **done**

`users.getProfile` is outside `gmail.send`, so auth may store an empty `email`. Set:

```env
SENDER_EMAIL=you@gmail.com
```

`get_sender_email()` prefers `SENDER_EMAIL` over profile/token. `append_to_google_doc` does not need it.

---

## 4. Secret & token strategy on Vercel

Vercel Serverless Functions have a read-only bundle and an ephemeral `/tmp` directory. Keyring and persistent volumes are unavailable. Use **environment variables + `/tmp` bootstrap**:

| Config | Value |
|--------|--------|
| `GOOGLE_CLIENT_ID` | OAuth client id |
| `GOOGLE_CLIENT_SECRET` | OAuth client secret |
| `GOOGLE_TOKEN_PATH` | `/tmp/token.json` |
| `TOKEN_ENCRYPTION_KEY` | Fernet key matching local token |
| `TOKEN_BLOB_B64` | `base64` of local encrypted `token.json` |
| `SENDER_EMAIL` | Your Gmail address |

Generate the blob locally (PowerShell):

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("token.json"))
```

Or bash: `base64 -w0 token.json`

On cold start, Python decodes `TOKEN_BLOB_B64` and writes it to `GOOGLE_TOKEN_PATH` (`/tmp/token.json`) with `0600` permissions. Leave `GOOGLE_CLIENT_SECRETS_FILE` unset.

---

## 5. Vercel setup steps

### 5.1 Create project

1. Push this repo to GitHub (secrets excluded).
2. [Vercel](https://vercel.com) → **Add New…** → **Project** → import `gmail_gdoc_MCP`.
3. Framework Preset: **Other** (Python Serverless Function).
4. Root Directory: `.` (repo root).

### 5.2 Project settings

| Setting | Value |
|---------|--------|
| Framework Preset | Other |
| Build Command | (leave default / empty) |
| Output Directory | (leave default / empty) |
| Python Version | 3.11+ (matches `pyproject.toml`) |
| Function Max Duration | 30s–60s (if configurable on plan) |

### 5.3 Environment variables

Set in Vercel → Project → **Settings** → **Environment Variables** (Production, and Preview if desired):

```env
MCP_TRANSPORT=http
MCP_API_KEY=<strong-random>
GOOGLE_CLIENT_ID=<from-google-cloud>
GOOGLE_CLIENT_SECRET=<from-google-cloud>
GOOGLE_TOKEN_PATH=/tmp/token.json
TOKEN_ENCRYPTION_KEY=<same-as-local>
TOKEN_BLOB_B64=<base64-of-encrypted-token.json>
SENDER_EMAIL=you@gmail.com
LOG_LEVEL=INFO

# Optional hardening
# ALLOWED_RECIPIENT_DOMAINS=yourdomain.com
# BLOCKED_RECIPIENTS=
# ALLOWED_DOC_IDS=
# EMAIL_RATE_LIMIT_PER_HOUR=20
# DOC_APPEND_RATE_LIMIT_PER_HOUR=60
# CORS_ORIGINS=https://claude.ai,https://chatgpt.com
```

Leave `GOOGLE_CLIENT_SECRETS_FILE` and `AUDIT_LOG_PATH` unset (rely on Vercel Runtime Logs for structured JSON stderr logs).

### 5.4 Deploy

Click **Deploy** (or push to `main` for automatic deploys). Check **Logs** in the Vercel dashboard to confirm the function boots without “MCP_API_KEY is required” or token decrypt errors.

---

## 6. Verification

### 6.1 Health (no auth)

```bash
curl -sS https://<your-project>.vercel.app/health
# {"status":"ok"}
```

### 6.2 Auth gate

```bash
curl -sS -o /dev/null -w "%{http_code}\n" https://<your-project>.vercel.app/mcp
# 401

curl -sS -o /dev/null -w "%{http_code}\n" \
  -H "Authorization: Bearer wrong" \
  https://<your-project>.vercel.app/mcp
# 401
```

### 6.3 MCP client config

```json
{
  "mcpServers": {
    "productivity": {
      "url": "https://<your-project>.vercel.app/mcp",
      "headers": {
        "Authorization": "Bearer <MCP_API_KEY>"
      }
    }
  }
}
```

### 6.4 Tool smoke

1. MCP Inspector or Cursor: `tools/list` → exactly `send_email`, `append_to_google_doc`.
2. Call both with `dry_run: true`.
3. One real `append_to_google_doc` to a test doc; one real `send_email` to yourself.

---

## 7. Client connectivity notes

| Client | Notes |
|--------|--------|
| Custom agent / OpenAI remote MCP | Use HTTPS `/mcp` + bearer header |
| Cursor | Remote URL config as above |
| Claude Desktop / Code | Remote MCP URL if supported in your build |
| claude.ai / ChatGPT connectors | May expect MCP OAuth 2.1 — **not** in v1; static bearer may be insufficient until v1.1 |

---

## 8. Operations

| Topic | Practice |
|-------|----------|
| Logs | Vercel → Project → **Logs** (structured JSON on stderr: `tool`, `status`, `error_code`, `duration_ms`) |
| Rotate API key | Update `MCP_API_KEY` in Vercel env vars, redeploy, update all clients |
| Re-auth Google | Run `mcp-productivity auth` locally → regenerate `TOKEN_BLOB_B64` → update Vercel env var and redeploy |
| Scaling | Automatic serverless scaling; note in-process rate limits are per warm instance |
| Cost | Free Hobby tier suitable for personal/demo use; watch function execution duration |
| Domains | Optional custom domain + automatic Vercel TLS |

---

## 9. Security checklist

- [ ] `MCP_API_KEY` is long, random, and only in Vercel env vars + client configs
- [ ] `TOKEN_ENCRYPTION_KEY`, `TOKEN_BLOB_B64`, and Google client secret never committed
- [ ] `TOKEN_BLOB_B64` encodes the **encrypted** Fernet token blob, never plaintext OAuth JSON
- [ ] Prefer allowlists in production (`ALLOWED_DOC_IDS`, `ALLOWED_RECIPIENT_DOMAINS`)
- [ ] `/health` stays public; `/mcp` never public without bearer
- [ ] Do not log token contents, email bodies, or doc content (already enforced in code)

---

## 10. Rollback / failure modes

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| 500 on startup: “MCP_API_KEY is required” | Missing env var | Set `MCP_API_KEY` in Vercel and redeploy |
| 404 on `/mcp` or `/health` | Missing/misconfigured `vercel.json` rewrites | Verify rewrites point to `/api/index.py` |
| 400/404 “Session not found” on `/mcp` | Stateful HTTP across serverless instances | Enable `stateless_http=True` in `create_http_app()` |
| Tool `AUTH_REQUIRED` | Missing `TOKEN_BLOB_B64`, wrong `GOOGLE_TOKEN_PATH`, or key mismatch | Set `GOOGLE_TOKEN_PATH=/tmp/token.json` and match `TOKEN_ENCRYPTION_KEY` |
| Read-only filesystem error | `GOOGLE_TOKEN_PATH` or `AUDIT_LOG_PATH` points outside `/tmp` | Point writable paths to `/tmp/...` or unset `AUDIT_LOG_PATH` |
| Tool `PERMISSION_DENIED` | Doc not shared / wrong Google account | Share doc with the connected account |
| `send_email` fails after auth | Empty sender email (profile scope gap) | Set `SENDER_EMAIL` (§3.5) |
| Function timeout (504) | Slow Google API + retries exceed plan limit | Keep retry backoff bounded; increase function max duration if supported |

---

## 11. Milestone order

| Step | Task | Done when |
|------|------|-----------|
| M1 | Vercel ASGI entrypoint (`api/index.py`, `vercel.json`, stateless HTTP, `/tmp` token bootstrap) | Local ASGI smoke passes |
| M2 | Vercel project + public URL | `/health` → 200 |
| M3 | Env secrets + `TOKEN_BLOB_B64` | No `AUTH_REQUIRED` on `dry_run` |
| M4 | Bearer verified | Unauthed `/mcp` → 401 |
| M5 | Client connected | `tools/list` from Cursor or Inspector |
| M6 | Live tool calls | One real append + one real send |

---

## 12. Follow-ups

Still optional later:

1. Custom domain + tighter `CORS_ORIGINS`.
2. v1.1 MCP OAuth 2.1 for hosted connectors (claude.ai / ChatGPT).
3. Shared rate limiting via Upstash Redis / Vercel KV so limits apply globally across serverless instances.

---

## 13. Quick reference

```text
Health:     GET  https://<project>.vercel.app/health
MCP:        POST https://<project>.vercel.app/mcp
Header:     Authorization: Bearer <MCP_API_KEY>
Entrypoint: api/index.py (Starlette ASGI, stateless Streamable HTTP)
Config:     vercel.json (rewrites /health and /mcp → /api/index.py)
Auth:       Local `mcp-productivity auth` → TOKEN_BLOB_B64 → /tmp/token.json
```

Related docs: [problemStatement.md](./problemStatement.md) §7–8, [architecture.md](./architecture.md) §5–12, [README.md](./README.md).
