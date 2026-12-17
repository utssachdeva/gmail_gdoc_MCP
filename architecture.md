# Architecture: Universal Productivity MCP Server

**Status:** v1 (implemented)  
**Date:** 2026-12-15  
**Requirements:** [problemStatement.md](./problemStatement.md)  
**Build plan:** [implementation.md](./implementation.md)

This document describes the system architecture derived from the problem statement: boundaries, layers, modules, auth, safety, transports, and key decisions.

---

## 1. Purpose

The server is a **thin, policy-enforcing adapter** between any MCP client and two Google APIs (Gmail send, Docs append). Clients reason and decide; the server:

1. Advertises exactly two tools with complete JSON Schema (`send_email`, `append_to_google_doc`).
2. Validates every call independently of the LLM.
3. Enforces allowlists, rate limits, and HTML sanitisation.
4. Calls Google with a single stored OAuth identity.
5. Returns structured success or error payloads the agent can branch on.

### Design principles

| Principle | Implication |
|-----------|-------------|
| Client-agnostic | Official MCP SDK only; no Cursor/Claude/OpenAI-specific branches |
| Least privilege | `gmail.send` + `documents` scopes only; no mail read |
| Server-side policy | Guardrails in code, not prompts |
| Stdout is sacred | stdio: JSON-RPC on stdout; logs on **stderr** only |
| Secrets never leak | Tokens, bodies, and doc content never appear in logs |
| Explicit side effects | `dry_run` first-class; tools annotated as writes for client approval |
| Swappable email | `EmailProvider` protocol; `GmailProvider` in v1 |

**v1 identity:** one Google account per server process.

---

## 2. System context

```
┌─────────────────────────────────────────────────────────────────┐
│ MCP clients (any spec-compliant host)                           │
│ Custom agent │ Cursor │ Claude Desktop/Code │ claude.ai │ GPT   │
└───────────────────────────────┬─────────────────────────────────┘
                                │
          stdio (local JSON-RPC)│  Streamable HTTP (remote)
                                │  Authorization: Bearer MCP_API_KEY
┌───────────────────────────────▼─────────────────────────────────┐
│ Productivity MCP Server                                         │
│ MCPServer + transports + tools + policy + Google auth           │
└───────────────┬───────────────────────────────┬─────────────────┘
                │ HTTPS OAuth 2.0                │ filesystem / keyring
                ▼                               ▼
┌───────────────────────────┐     ┌──────────────────────────────┐
│ Gmail API                 │     │ Token store + audit JSONL    │
│ Docs API                  │     │ ~/.mcp-productivity/         │
└───────────────────────────┘     └──────────────────────────────┘
```

**Trust boundaries**

1. **Client → server (stdio):** OS user who launched the process; no extra auth.
2. **Client → server (HTTP):** anyone who can reach `/mcp`; must present `MCP_API_KEY`.
3. **Server → Google:** OAuth 2.0 refresh token; Google ACLs remain authoritative for mailbox and docs.

---

## 3. Layered request pipeline

Every `tools/call` walks the same path:

```
Transport (stdio | Streamable HTTP + bearer)
    → MCPServer tool registry (schema + annotations)
        → Pydantic validation
            → Policy (recipients / docs / caps)
                → Rate limiter
                    → dry_run? preview + audit
                    → else Provider (Gmail / Docs) + retries
                        → Structured success | error
                            → Audit JSONL (hashes only)
```

Validation and policy failures never reach Google. Google 4xx/5xx map to the error contract before leaving the server.

---

## 4. Runtime stack

| Concern | Choice |
|---------|--------|
| Language | Python 3.11+ |
| MCP | Official SDK `mcp.server.MCPServer` (v2 successor to FastMCP) |
| Validation | Pydantic v2 |
| Google | `google-api-python-client`, `google-auth-oauthlib` |
| Token store | OS `keyring`, encrypted file fallback (Fernet) |
| HTML | `bleach` + strip of script/style content |
| HTTP | Starlette app from SDK + uvicorn; bearer middleware |
| Config | `pydantic-settings` + `.env` |
| Packaging | `src/mcp_productivity`, console script `mcp-productivity` |

---

## 5. Process entry points

```
mcp-productivity --transport stdio          # default
mcp-productivity --transport http --port 8080
mcp-productivity auth                       # one-time Google consent
```

| Mode | Behaviour |
|------|-----------|
| **stdio** | JSON-RPC on stdin/stdout; logs → stderr; no bind; no bearer |
| **HTTP** | Streamable HTTP at `/mcp`; `GET /health`; HTTPS via reverse proxy |
| **auth** | Loopback OAuth; stores refresh token; exits |

HTTP refuses to start if `MCP_API_KEY` is missing (fail closed).

---

## 6. Module map (as implemented)

```
src/mcp_productivity/
├── cli.py                 # argparse: transport | auth
├── server.py              # MCPServer, tools, bearer middleware, run_*
├── config.py              # Settings from env
├── errors.py              # ErrorCode, ToolError, CallToolResult helpers
├── models/
│   ├── email.py           # SendEmailInput / Result / Preview
│   └── docs.py            # AppendDocInput / Result / Preview
├── tools/
│   ├── send_email.py      # validate → policy → provider
│   └── append_doc.py
├── providers/
│   ├── email_base.py      # EmailProvider Protocol
│   ├── gmail.py           # users.messages.send
│   ├── docs.py            # documents.get + append-only batchUpdate
│   └── retry.py           # 429/5xx backoff
├── google_auth.py         # consent, refresh (mutex), sender email
├── token_store.py         # keyring + encrypted file
├── policy.py              # allow/block lists
├── ratelimit.py           # in-process sliding window
├── sanitize.py            # HTML
├── docs_id.py             # URL or raw ID → document_id
├── mime.py                # RFC 2822 + base64url
├── audit.py               # append-only JSONL
└── logging.py             # JSON lines to stderr
```

### Responsibilities

| Layer | Owns | Must not |
|-------|------|----------|
| `server.py` | Registration, transports, HTTP auth | Business rules / Google calls |
| `tools/*` | Orchestration, dry_run, audit | Raw HTTP to Google |
| `providers/*` | API shapes + retries | Recipient/doc policy |
| `policy` / `ratelimit` | Guardrails | I/O to Google |
| `google_auth` | Credentials | Tool schemas |

### Email provider interface

```python
class EmailProvider(Protocol):
    def send(self, req: EmailSendRequest) -> EmailSendResult: ...
```

v1: `GmailProvider`. Later: SMTP / Microsoft Graph without changing the MCP tool contract.

---

## 7. MCP tool surface

`tools/list` returns **exactly two** tools.

**Annotations (both):**  
`readOnlyHint=false`, `destructiveHint=false`, `idempotentHint=false`, `openWorldHint=true`  
→ clients can require human approval before writes.

### 7.1 `send_email`

1. Validate recipients (1–20 `to`; total to+cc+bcc ≤ 20), subject, body.
2. Sanitize HTML if `body_format=html`.
3. Policy + rate limit (default 20/hour).
4. `dry_run` → preview (`status: preview`); no Gmail send.
5. Else RFC 2822 → base64url → `users.messages.send`.
6. Return `message_id`, `thread_id`, `recipients`, `sent_at`.

### 7.2 `append_to_google_doc`

1. Parse `document` (raw ID or `docs.google.com/document/d/<id>/...`).
2. Policy (`ALLOWED_DOC_IDS`) + rate limit (default 60/hour).
3. `documents.get` for title / existence.
4. `dry_run` → preview; get allowed, no `batchUpdate`.
5. Else `batchUpdate` with `insertText` at end-of-body; optional Heading 2; optional timestamp; separator.
6. **Invariant:** never `deleteContentRange` / `replaceAllText`.

### 7.3 Error contract

All failures return MCP `CallToolResult` with `isError: true` and:

```json
{
  "status": "error",
  "error_code": "DOC_NOT_FOUND",
  "message": "...",
  "retryable": false,
  "hint": "..."
}
```

| Code | Trigger | Retryable |
|------|---------|-----------|
| `VALIDATION_ERROR` | Schema / business rules | no |
| `AUTH_REQUIRED` | Missing / revoked token | no |
| `PERMISSION_DENIED` | 403, missing scope, doc outside allowlist | no |
| `DOC_NOT_FOUND` | Invalid / inaccessible doc | no |
| `RECIPIENT_BLOCKED` | Allowlist / blocklist | no |
| `RATE_LIMITED` | Local or Google 429 | yes |
| `UPSTREAM_ERROR` | 5xx / timeout after retries | yes |

Upstream: max 3 attempts, backoff 0.5s / 1s / 2s; no retry on 400/401/403/404.

---

## 8. Authentication

### Google (server → APIs)

- Scopes: `gmail.send`, `documents`.
- CLI: `mcp-productivity auth` (loopback, `access_type=offline`, `prompt=consent`).
- Store: keyring primary; `GOOGLE_TOKEN_PATH` + `TOKEN_ENCRYPTION_KEY` fallback (fail closed — no plaintext).
- Runtime: `get_credentials()` refreshes under a process-wide lock; tokens never logged.

### MCP HTTP (client → server)

- v1: `Authorization: Bearer <MCP_API_KEY>` (constant-time compare).
- `/health` is public (liveness only).
- stdio: no bearer (local process trust).
- v1.1 (planned): MCP OAuth 2.1 for hosted connectors (claude.ai / ChatGPT).

---

## 9. Safety and audit

| Guardrail | Config |
|-----------|--------|
| Recipient domains | `ALLOWED_RECIPIENT_DOMAINS` |
| Recipient blocklist | `BLOCKED_RECIPIENTS` |
| Doc allowlist | `ALLOWED_DOC_IDS` |
| Rate limits | `EMAIL_RATE_LIMIT_PER_HOUR`, `DOC_APPEND_RATE_LIMIT_PER_HOUR` |
| HTML | Strip scripts/handlers; allow http(s)/mailto links only |
| Dry run | Both tools |
| Audit | JSONL: timestamp, tool, client_id, **hash** of target, status — no bodies |

Empty allowlist env = feature off. Rate limiter is in-process (single replica in v1).

---

## 10. Sequence diagrams

### stdio: send email

```
Client                    MCP Server                 Gmail
  | spawn --transport stdio  |                          |
  | initialize / tools/list  |                          |
  | tools/call send_email    |                          |
  |                          | validate + policy        |
  |                          | refresh token if needed  |
  |                          | messages.send ---------->|
  |                          |<----- id, threadId       |
  |                          | audit                    |
  |<---- {status:sent,...}   |                          |
```

### HTTP: auth vs tool error

```
Agent                     HTTP                       Docs
  | POST /mcp (bad Bearer)  |                          |
  |<---- 401                |                          |
  | POST /mcp (ok) + call   |                          |
  |                         | documents.get ---------->|
  |                         |<---- 404                 |
  |<---- isError DOC_NOT_FOUND                         |
```

401 = transport misconfig. Structured tool errors = agent-recoverable.

---

## 11. Configuration

All via env / `.env` (see `.env.example`):

| Variable | Role |
|----------|------|
| `GOOGLE_CLIENT_ID` / `SECRET` or `GOOGLE_CLIENT_SECRETS_FILE` | OAuth client |
| `GOOGLE_TOKEN_PATH`, `TOKEN_ENCRYPTION_KEY` | File token store |
| `MCP_API_KEY`, `PORT`, `HOST`, `CORS_ORIGINS` | HTTP |
| `ALLOWED_*`, `BLOCKED_RECIPIENTS` | Policy |
| `*_RATE_LIMIT_PER_HOUR` | Quotas |
| `AUDIT_LOG_PATH`, `LOG_LEVEL` | Observability |

---

## 12. Deployment

| Mode | Pattern |
|------|---------|
| Local IDE | venv + stdio in `.cursor/mcp.json` / Claude desktop config |
| Remote | Container → TLS terminator → `:8080`; mount encrypted token as secret |
| Docker | Non-root image; `mcp-productivity --transport http` |

Single replica for v1 rate limits. No cloud-specific APIs in code.

---

## 13. Observability & NFRs

- Structured JSON logs on stderr (`event`, `tool`, `duration_ms`, `status`, `error_code`).
- p95 server-side work target &lt; 3s excluding Google spikes; log `google_ms` vs total when useful.
- `/health` → `{ "status": "ok" }` without secrets.

---

## 14. Testing architecture

| Layer | Approach |
|-------|----------|
| Unit | Mock providers; validation, docs_id, mime, policy, sanitize, dry_run, retries |
| Integration | `RUN_GOOGLE_IT=1` + sandbox Gmail/Doc |
| Protocol | MCP Inspector on both transports |
| Safety | Blocked recipients, foreign docs, rate trips, oversized inputs |

Coverage gate: ≥80% on tools, policy, models, mime, docs_id, sanitize, errors.

---

## 15. Architecture decisions

| ADR | Decision |
|-----|----------|
| ADR-1 | Python + official MCP `MCPServer` |
| ADR-2 | Single Google user per instance |
| ADR-3 | Confirmation left to client UI; `dry_run` optional (not required) |
| ADR-4 | HTTP auth = static bearer in v1; MCP OAuth later |
| ADR-5 | Host-agnostic containers (Cloud Run–shaped) |
| ADR-6 | Docs append = plain text; Heading 2 only styled option |
| ADR-7 | No attachments in v1 (Drive file IDs possible in v2) |
| ADR-8 | `horizontal_rule` = insertText of box-drawing chars (append-only) |

---

## 16. Out of scope (v1)

Mail read/search/delete · create/delete Docs · overwrite existing content · attachments · Markdown→Docs styles · SMTP/Outlook implementations · multi-tenant billing · MCP Resources/Prompts · shared rate limits across replicas.

---

## 17. Traceability

| Problem statement | Architecture |
|-------------------|--------------|
| §3 Goals G1–G6 | §§1, 5, 7, 8, 9 |
| §6 Tool contracts | §7 |
| §6.3 Errors | §7.3 |
| §7 Transports | §5, §10 |
| §8 Auth | §8 |
| §9 Safety | §9 |
| §10 NFRs | §13 |
| §11 Suggested shape | §§3–6 (refined to implemented layout) |
| §13–15 Test / accept / milestones | §14, [implementation.md](./implementation.md) |
| §16 Open questions | §15 ADRs |

**Conflict rule:** [problemStatement.md](./problemStatement.md) wins for external contracts; this file wins for internal structure; [implementation.md](./implementation.md) wins for build order, edge cases, and metrics.
