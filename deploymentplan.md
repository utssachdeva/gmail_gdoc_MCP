# Deployment Plan: Railway (HTTP MCP Server)

**Target:** Streamable HTTP mode of the Universal Productivity MCP Server  
**Why Railway:** Long-running container, Dockerfile-native, HTTPS URL, env/secrets — fits [architecture.md](./architecture.md) §12 better than serverless (Vercel).  
**Out of scope:** stdio local clients, multi-replica rate sharing, MCP OAuth 2.1 (v1.1).

---

## 1. Goals

| # | Outcome |
|---|--------|
| D1 | Public `https://<service>.up.railway.app/mcp` (or custom domain) serving Streamable HTTP |
| D2 | `GET /health` returns `{ "status": "ok" }` without auth |
| D3 | All other routes require `Authorization: Bearer <MCP_API_KEY>` |
| D4 | Google send + Docs append work with the same encrypted refresh token used locally |
| D5 | Secrets never committed; single replica (v1 rate limits are in-process) |

---

## 2. Architecture on Railway

```
MCP client (Cursor / Claude / custom agent)
        │  HTTPS + Bearer MCP_API_KEY
        ▼
Railway edge (TLS)
        │
        ▼
Docker container (this repo Dockerfile)
  mcp-productivity --transport http
  ├── POST /mcp     (Streamable HTTP)
  ├── GET  /health  (public)
  └── Google APIs via OAuth refresh token (encrypted file or keyring N/A in container)
```

**Trust model**

- Client → server: static bearer (`MCP_API_KEY`).
- Server → Google: refresh token from encrypted `GOOGLE_TOKEN_PATH` + `TOKEN_ENCRYPTION_KEY`.
- One Google account per service instance (ADR-2).

---

## 3. Pre-deploy checklist (local)

Complete these **before** creating the Railway service.

### 3.1 Repo hygiene

- [ ] `Credentials.json` / `credentials.json`, `.env`, `token.json` are gitignored and **not** pushed.
- [ ] Dockerfile builds locally:

```bash
docker build -t mcp-productivity .
```

### 3.2 Fix PORT binding (required for Railway) — **done**

Railway injects `PORT`. The Dockerfile no longer hardcodes `--port 8080`.

- `scripts/docker-entrypoint.sh` appends `--port $PORT` when the CLI was not given `--port`.
- `railway.toml` start command: `mcp-productivity --transport http --host 0.0.0.0`.

### 3.3 Google OAuth (local, once)

Interactive consent does **not** run well inside Railway. Do it locally:

```bash
# With .env pointing at Credentials.json + TOKEN_ENCRYPTION_KEY + GOOGLE_TOKEN_PATH
mcp-productivity auth
```

Confirm:

- Encrypted token file exists (e.g. `token.json`).
- Same `TOKEN_ENCRYPTION_KEY` will be set on Railway (must match or decrypt fails).

### 3.4 Generate / collect secrets

| Secret | How |
|--------|-----|
| `MCP_API_KEY` | Long random string (e.g. `python -c "import secrets; print(secrets.token_urlsafe(32))"`) |
| `TOKEN_ENCRYPTION_KEY` | Same Fernet key used when creating `token.json` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | From Google Cloud OAuth client (preferred on Railway vs shipping the JSON file) |
| Encrypted token bytes | Local `token.json` contents (Fernet blob) |

Optional policy: `ALLOWED_RECIPIENT_DOMAINS`, `BLOCKED_RECIPIENTS`, `ALLOWED_DOC_IDS`, rate limits.

### 3.5 Sender email — **done**

`users.getProfile` is outside `gmail.send`, so auth may store an empty `email`. Set:

```env
SENDER_EMAIL=you@gmail.com
```

`get_sender_email()` prefers `SENDER_EMAIL` over profile/token. `append_to_google_doc` does not need it.

---

## 4. Secret & file strategy on Railway

Containers have an ephemeral filesystem. Keyring is unreliable in Railway. Use **env + volume** (or env-only client secrets).

### Recommended (env + `TOKEN_BLOB_B64`, no volume required)

| Config | Value |
|--------|--------|
| `GOOGLE_CLIENT_ID` | OAuth client id |
| `GOOGLE_CLIENT_SECRET` | OAuth client secret |
| `GOOGLE_TOKEN_PATH` | `/data/token.json` (Dockerfile default) |
| `TOKEN_ENCRYPTION_KEY` | Fernet key matching local token |
| `TOKEN_BLOB_B64` | `base64` of local encrypted `token.json` |
| `SENDER_EMAIL` | Your Gmail address |

Generate the blob locally (PowerShell):

```powershell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("token.json"))
```

Or bash: `base64 -w0 token.json`

Entrypoint writes the file on first boot (set `FORCE_TOKEN_BOOTSTRAP=1` to overwrite).

### Alternative (volume)

Mount a Railway volume at `/data` and copy encrypted `token.json` once. You can omit `TOKEN_BLOB_B64`.

Do **not** set `GOOGLE_CLIENT_SECRETS_FILE` unless you also mount that JSON into the image/volume.

---

## 5. Railway setup steps

### 5.1 Create project

1. Push this repo to GitHub/GitLab (secrets excluded).
2. [Railway](https://railway.app) → **New Project** → **Deploy from GitHub repo**.
3. Select this repository.
4. Railway should detect the **Dockerfile**. If not: Settings → Build → Builder = Dockerfile.

### 5.2 Service settings

| Setting | Value |
|---------|--------|
| Build | Dockerfile (root) |
| Start command | `mcp-productivity --transport http --host 0.0.0.0 --port $PORT` |
| Replicas | **1** (in-process rate limits) |
| Restart | On failure |
| Public networking | Enable HTTP; generate domain |

Health check (optional but recommended):

- Path: `/health`
- Expect: HTTP 200

### 5.3 Environment variables

Set in Railway → Variables (mark sensitive as secrets):

```env
MCP_TRANSPORT=http
HOST=0.0.0.0
MCP_API_KEY=<strong-random>
GOOGLE_CLIENT_ID=<from-google-cloud>
GOOGLE_CLIENT_SECRET=<from-google-cloud>
GOOGLE_TOKEN_PATH=/data/token.json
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
# AUDIT_LOG_PATH=/data/audit.jsonl
```

Leave `GOOGLE_CLIENT_SECRETS_FILE` unset when using id/secret env vars.

### 5.4 Token on disk (+ optional volume)

1. Prefer `TOKEN_BLOB_B64` so the entrypoint creates `/data/token.json` at boot.
2. Optional: mount a volume at `/data` if you want the token/audit to survive rebuilds without re-setting the blob.
3. Optionally set `AUDIT_LOG_PATH=/data/audit.jsonl`.

### 5.5 Deploy

Trigger deploy. In logs you should see uvicorn/Starlette start without “MCP_API_KEY is required” or auth decrypt errors.

---

## 6. Verification

### 6.1 Health (no auth)

```bash
curl -sS https://<your-service>.up.railway.app/health
# {"status":"ok"}
```

### 6.2 Auth gate

```bash
curl -sS -o /dev/null -w "%{http_code}\n" https://<your-service>.up.railway.app/mcp
# 401

curl -sS -o /dev/null -w "%{http_code}\n" \
  -H "Authorization: Bearer wrong" \
  https://<your-service>.up.railway.app/mcp
# 401
```

### 6.3 MCP client config

```json
{
  "mcpServers": {
    "productivity": {
      "url": "https://<your-service>.up.railway.app/mcp",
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
3. One real `append_to_google_doc` to a test doc; one real `send_email` to yourself (after sender-email caveat is resolved).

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
| Logs | Railway logs = structured JSON on stderr (`tool`, `status`, `error_code`, `duration_ms`) |
| Rotate API key | Change `MCP_API_KEY`, redeploy, update all clients |
| Re-auth Google | Run `mcp-productivity auth` locally → replace `/data/token.json` (keep same encryption key or update both) |
| Scaling | Stay at **1** replica in v1 |
| Cost | Hobby/trial fine for demos; expect always-on container cost vs serverless |
| Domains | Optional custom domain + Railway TLS |

---

## 9. Security checklist

- [ ] `MCP_API_KEY` is long, random, and only in Railway secrets + client configs
- [ ] `TOKEN_ENCRYPTION_KEY` and Google client secret never committed
- [ ] Token file on volume is the **encrypted** blob, not Node-style plaintext OAuth JSON
- [ ] Prefer allowlists in production (`ALLOWED_DOC_IDS`, `ALLOWED_RECIPIENT_DOMAINS`)
- [ ] `/health` stays public; `/mcp` never public without bearer
- [ ] Do not log token contents, email bodies, or doc content (already enforced in code)

---

## 10. Rollback / failure modes

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Deploy crash: “MCP_API_KEY is required” | Missing env | Set `MCP_API_KEY` |
| 502 / connection refused | Wrong port / CMD ignores `$PORT` | Start with `--port $PORT` or map service port 8080 |
| Tool `AUTH_REQUIRED` | Missing/wrong token or encryption key | Remount token; match `TOKEN_ENCRYPTION_KEY` |
| Tool `PERMISSION_DENIED` | Doc not shared / wrong Google account | Share doc with the connected account |
| `send_email` fails after auth | Empty sender email (profile scope gap) | Set `SENDER_EMAIL` (§3.5) |
| Rate limit errors under load | Single-process limiter or Google 429 | Lower traffic or raise limits; stay single replica |

---

## 11. Milestone order

| Step | Task | Done when |
|------|------|-----------|
| M1 | PORT-aware start command | **Implemented** — entrypoint + `railway.toml` |
| M2 | Railway service + public URL | `/health` → 200 |
| M3 | Env secrets + volume token | No `AUTH_REQUIRED` on dry_run |
| M4 | Bearer verified | Unauthed `/mcp` → 401 |
| M5 | Client connected | `tools/list` from Cursor or Inspector |
| M6 | Live tool calls | One real append (+ email after sender fix) |

---

## 12. Follow-ups

**Implemented in repo:** `TOKEN_BLOB_B64` entrypoint, `SENDER_EMAIL`, `railway.toml`, PORT-aware Docker start.

Still optional later:

1. Custom domain + tighter `CORS_ORIGINS`.
2. v1.1 MCP OAuth 2.1 for hosted connectors (claude.ai / ChatGPT).
3. Persist `/data` on a Railway volume if you want audit/token to survive without re-bootstrapping.

---

## 13. Quick reference

```text
Health:  GET  https://<host>/health
MCP:     POST https://<host>/mcp
Header:  Authorization: Bearer <MCP_API_KEY>
Image:   Dockerfile (non-root appuser)
Auth:    Local `mcp-productivity auth` → encrypted token on /data
```

Related docs: [problemStatement.md](./problemStatement.md) §7–8, [architecture.md](./architecture.md) §5–12, [README.md](./README.md).
