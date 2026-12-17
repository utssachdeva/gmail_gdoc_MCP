# Problem Statement: Universal Productivity MCP Server (Email + Google Docs)

## 1. Overview

Build a **Model Context Protocol (MCP) server** that gives any AI agent two real-world actions:

1. **`send_email`**: send an email on the user's behalf.
2. **`append_to_google_doc`**: append content to the end of an existing Google Doc.

The server must be **client-agnostic**. The same server, without code changes, should work with a custom-built AI agent, Cursor, Claude (Desktop, Code and claude.ai), ChatGPT / the OpenAI Agents SDK, and any other MCP-compliant client.

---

## 2. Problem

AI agents can reason and draft content well, but they can't act in the user's workspace. Today, each agent framework needs its own custom integration with Gmail and Google Docs. That means:

- **Duplicated effort.** The same Gmail/Docs logic gets rebuilt for every agent or IDE.
- **Inconsistent behaviour.** Each integration validates, handles errors and enforces safety differently.
- **Credential sprawl.** OAuth tokens end up copied into several tools.
- **Lock-in.** An integration built for one client can't be reused in another.

MCP fixes this with a standard protocol: build the capability once as an MCP server, and every compliant client can find and call it.

---

## 3. Goals

| # | Goal |
|---|------|
| G1 | Expose exactly two well-defined MCP tools: `send_email` and `append_to_google_doc` |
| G2 | Work with any MCP client through **both** standard transports: `stdio` (local) and **Streamable HTTP** (remote) |
| G3 | Authenticate once with Google OAuth 2.0 and reuse the tokens for both tools |
| G4 | Return structured, machine-readable results and errors that an agent can act on |
| G5 | Include safety guardrails so an agent can't spam, leak data or write to the wrong document |
| G6 | Make setup in any client a config change of 5 minutes or less |

## 4. Non-Goals (v1)

- Reading, searching or deleting emails
- Creating new Google Docs, or editing or deleting existing content (append only)
- Email attachments (planned for v2)
- Multi-tenant SaaS hosting with per-user billing
- Email providers other than Gmail. The design must still allow an SMTP or Outlook adapter later (see §9).

---

## 5. Target Clients and Compatibility

| Client | Transport | Connection method |
|--------|-----------|-------------------|
| Custom AI agent (Python/TS) | stdio or HTTP | Official MCP client SDK |
| Cursor | stdio or HTTP | `.cursor/mcp.json` |
| Claude Desktop / Claude Code | stdio or HTTP | `claude_desktop_config.json` / `claude mcp add` |
| claude.ai (custom connector) | Streamable HTTP | Public HTTPS URL + OAuth |
| ChatGPT / OpenAI Agents SDK / Responses API | Streamable HTTP | Remote MCP server URL |
| Any other MCP-compliant client | stdio or HTTP | Standard MCP handshake |

**Requirement:** use the official MCP SDK and follow the current stable MCP specification. No client-specific code paths.

---

## 6. Functional Requirements

### 6.1 Tool: `send_email`

**Description (shown to the LLM):**
> Sends an email from the authenticated Gmail account. Use only when the user has clearly asked for an email to be sent. Returns the sent message ID.

**Input schema:**

| Field | Type | Required | Rules |
|-------|------|----------|-------|
| `to` | `string[]` | ✅ | 1–20 valid email addresses |
| `cc` | `string[]` | ❌ | Valid email addresses |
| `bcc` | `string[]` | ❌ | Valid email addresses |
| `subject` | `string` | ✅ | 1–250 characters |
| `body` | `string` | ✅ | 1–50,000 characters |
| `body_format` | `"text"` \| `"html"` | ❌ | Default `"text"`; HTML is sanitised |
| `reply_to` | `string` | ❌ | A valid email address |
| `dry_run` | `boolean` | ❌ | Default `false`; if `true`, validates and returns a preview without sending |

**Output (success):**
```json
{
  "status": "sent",
  "message_id": "18c1f...",
  "thread_id": "18c1f...",
  "recipients": { "to": ["a@x.com"], "cc": [], "bcc": [] },
  "sent_at": "2026-12-14T10:30:00Z"
}
```

**Implementation:** Gmail API `users.messages.send`, with an RFC 2822 message encoded in base64url.

**Tool annotations:** `readOnlyHint: false`, `destructiveHint: false`, `idempotentHint: false`, `openWorldHint: true`

---

### 6.2 Tool: `append_to_google_doc`

**Description (shown to the LLM):**
> Appends text to the end of an existing Google Doc. Never overwrites or deletes existing content. Accepts a document ID or a full Google Docs URL.

**Input schema:**

| Field | Type | Required | Rules |
|-------|------|----------|-------|
| `document` | `string` | ✅ | A doc ID or a `docs.google.com/document/d/<id>/...` URL; the server extracts the ID |
| `content` | `string` | ✅ | 1–100,000 characters |
| `heading` | `string` | ❌ | If given, inserted as a Heading 2 before the content |
| `add_timestamp` | `boolean` | ❌ | Default `false`; adds an ISO timestamp line before the content |
| `separator` | `"none"` \| `"newline"` \| `"horizontal_rule"` | ❌ | Default `"newline"` |
| `dry_run` | `boolean` | ❌ | Default `false`; if `true`, returns the doc title and a preview without writing |

**Output (success):**
```json
{
  "status": "appended",
  "document_id": "1AbC...",
  "document_title": "Weekly Notes",
  "document_url": "https://docs.google.com/document/d/1AbC.../edit",
  "characters_appended": 842,
  "appended_at": "2026-12-14T10:31:00Z"
}
```

**Implementation:**
1. `documents.get` to confirm the doc exists and is accessible, and to read its title.
2. `documents.batchUpdate` with `insertText` at `endOfSegmentLocation`, plus an `updateParagraphStyle` request if `heading` is set.

**Tool annotations:** `readOnlyHint: false`, `destructiveHint: false`, `idempotentHint: false`, `openWorldHint: true`

---

### 6.3 Error Contract (both tools)

Errors are returned as MCP tool results with `isError: true` and a structured body, so the agent can recover on its own:

```json
{
  "status": "error",
  "error_code": "DOC_NOT_FOUND",
  "message": "Document 1AbC... not found or not shared with the authenticated account.",
  "retryable": false,
  "hint": "Ask the user to confirm the doc URL or share it with the connected Google account."
}
```

| `error_code` | Trigger | Retryable |
|--------------|---------|-----------|
| `VALIDATION_ERROR` | Input fails the schema or business rules | ❌ |
| `AUTH_REQUIRED` | No tokens, or the refresh token was revoked | ❌ |
| `PERMISSION_DENIED` | The account has no access to the doc, or a scope is missing | ❌ |
| `DOC_NOT_FOUND` | Invalid or inaccessible document ID | ❌ |
| `RECIPIENT_BLOCKED` | A recipient fails the allowlist or blocklist policy | ❌ |
| `RATE_LIMITED` | Over the server-side limit or the Google API quota | ✅ |
| `UPSTREAM_ERROR` | Google API 5xx or timeout | ✅ |

---

## 7. Transport Requirements

| Mode | Use case | Requirements |
|------|----------|--------------|
| **stdio** | Local use (Cursor, Claude Desktop, a local agent) | Default mode. No network port. Logs go to **stderr only**, because stdout is reserved for the protocol. |
| **Streamable HTTP** | Remote use (claude.ai, ChatGPT, cloud agents) | Single `/mcp` endpoint. HTTPS in production. Session handling as defined in the MCP spec. CORS configurable. |

Select the mode at startup: `--transport stdio|http` (and `--port` for HTTP).

---

## 8. Authentication and Authorization

### 8.1 Google (server to Google APIs)
- OAuth 2.0 with these **minimum scopes**:
  - `https://www.googleapis.com/auth/gmail.send` (send only; no read access)
  - `https://www.googleapis.com/auth/documents` (needed to edit *existing* docs that the app didn't create)
- A one-time local consent flow (`npx <server> auth` or `python -m server auth`) stores the refresh token encrypted, or in the OS keychain.
- Tokens refresh automatically. Token values never appear in tool output or logs.

### 8.2 Client (agent to MCP server, HTTP mode only)
- **v1:** a static bearer token (`MCP_API_KEY`) checked on every request.
- **v1.1:** OAuth 2.1 following the MCP Authorization spec, so that hosted clients such as claude.ai and ChatGPT can connect through their standard connector flow.
- stdio mode inherits trust from the local process, so it needs no extra auth.

---

## 9. Safety and Guardrails

Agents can be manipulated (for example by prompt injection from content they read), so the server enforces policy on its own and doesn't rely on the LLM to behave.

| Guardrail | Detail |
|-----------|--------|
| Recipient policy | Optional `ALLOWED_RECIPIENT_DOMAINS` and `BLOCKED_RECIPIENTS` env vars |
| Doc allowlist | Optional `ALLOWED_DOC_IDS`; if set, the server refuses all other docs |
| Rate limits | Defaults: 20 emails/hour, 60 doc appends/hour (configurable) |
| Recipient cap | Maximum 20 total recipients per email |
| Dry run | Both tools support `dry_run` for preview-then-confirm flows |
| Human-in-the-loop | Tool annotations mark both tools as write actions, so clients can ask for user approval |
| Audit log | Append-only JSONL: timestamp, tool, client ID, a hash of the target (recipient or doc ID), status. Message bodies and doc content are **not** logged. |
| HTML sanitisation | Strip scripts and event handlers from `body_format: "html"` |

**Extensibility:** email sending sits behind an `EmailProvider` interface (`GmailProvider` in v1), so SMTP or Microsoft Graph can be added later without changing the tool contract.

---

## 10. Non-Functional Requirements

| Category | Requirement |
|----------|-------------|
| Latency | p95 under 3 s per tool call, excluding Google API latency spikes |
| Reliability | Retry 5xx/429 with exponential backoff (max 3 attempts) |
| Configuration | All settings through env vars or a `.env` file; no hard-coded secrets |
| Portability | Runs on macOS, Windows and Linux; Docker image for HTTP mode |
| Observability | Structured JSON logs (to stderr in stdio mode); `/health` endpoint in HTTP mode |
| Code quality | Typed codebase (Python type hints + Pydantic, or TypeScript + Zod); 80%+ unit test coverage on tool logic |

---

## 11. Suggested Architecture

```
┌──────────────────────────────────────────────┐
│ MCP Clients: Custom Agent │ Cursor │ Claude  │
│              ChatGPT │ any MCP client        │
└───────────────┬──────────────────────────────┘
                │ stdio  /  Streamable HTTP
┌───────────────▼──────────────────────────────┐
│ MCP Server (official SDK)                     │
│  ├── Transport layer (stdio | http + auth)    │
│  ├── Tool registry                            │
│  │    ├── send_email                          │
│  │    └── append_to_google_doc                │
│  ├── Validation (Pydantic / Zod)              │
│  ├── Policy engine (allowlists, rate limits)  │
│  ├── Audit logger                             │
│  └── Google auth manager (token store/refresh)│
└───────────────┬──────────────────────────────┘
                │ HTTPS (OAuth 2.0)
┌───────────────▼──────────────────────────────┐
│ Gmail API  │  Google Docs API                 │
└──────────────────────────────────────────────┘
```

**Recommended stack:** Python 3.11+ with the official MCP Python SDK (FastMCP), `google-api-python-client` and Pydantic. The official TypeScript SDK is an equally valid choice.

**Suggested repo structure:**
```
mcp-productivity-server/
├── src/
│   ├── server.py            # entry point, transport selection
│   ├── tools/
│   │   ├── send_email.py
│   │   └── append_doc.py
│   ├── providers/
│   │   ├── email_base.py    # EmailProvider interface
│   │   └── gmail.py
│   ├── google_auth.py
│   ├── policy.py
│   └── audit.py
├── tests/
├── .env.example
├── Dockerfile
└── README.md                # setup + per-client config snippets
```

---

## 12. Client Configuration Examples (deliverable in README)

**Cursor / Claude Desktop (stdio):**
```json
{
  "mcpServers": {
    "productivity": {
      "command": "python",
      "args": ["-m", "src.server", "--transport", "stdio"],
      "env": { "GOOGLE_TOKEN_PATH": "~/.mcp-productivity/token.json" }
    }
  }
}
```

**Remote clients (HTTP):**
```json
{
  "mcpServers": {
    "productivity": {
      "url": "https://your-host.example.com/mcp",
      "headers": { "Authorization": "Bearer <MCP_API_KEY>" }
    }
  }
}
```

**Custom agent:** connect with the official MCP client SDK, call `tools/list` to discover the tools, then call `tools/call`.

---

## 13. Testing Strategy

| Layer | Approach |
|-------|----------|
| Unit | Mock the Google APIs; test validation, URL-to-ID parsing, MIME building and policy checks |
| Integration | A sandbox Gmail account and a test Google Doc; run end to end in CI behind a flag |
| Protocol | Check both transports with **MCP Inspector**: tool discovery, schemas and calls |
| Client smoke tests | Manually run one successful call per tool from Cursor, Claude Desktop and a custom agent |
| Safety | Tests for blocked recipients, non-allowlisted docs, rate-limit trips and oversized inputs |

---

## 14. Acceptance Criteria

- [ ] `tools/list` returns exactly two tools with complete JSON schemas and descriptions
- [ ] `send_email` delivers an email to a real inbox, and returns `message_id` and `thread_id`
- [ ] `append_to_google_doc` appends to the end of the doc and leaves existing content byte-for-byte unchanged
- [ ] `append_to_google_doc` accepts both a raw doc ID and a full Docs URL
- [ ] `dry_run: true` performs no side effect on either tool
- [ ] Every error path returns the structured error contract in §6.3
- [ ] The server works over **stdio** in Cursor and Claude Desktop with no code changes
- [ ] The server works over **Streamable HTTP** from a custom agent, with bearer auth enforced
- [ ] Rate limits and allowlists block requests when configured
- [ ] No tokens, email bodies or doc content appear in logs
- [ ] The README lets a new user go from clone to a first successful tool call in 15 minutes or less

---

## 15. Milestones

| Phase | Scope | Exit criteria |
|-------|-------|---------------|
| M1: Skeleton | MCP server, stdio transport, stub tools, MCP Inspector working | Tools discoverable |
| M2: Google auth | OAuth consent flow, token storage and refresh | Auth CLI works |
| M3: Tools | Real `send_email` + `append_to_google_doc`, validation, error contract | Unit + integration tests pass |
| M4: Remote | Streamable HTTP, bearer auth, `/health`, Dockerfile | Custom agent connects remotely |
| M5: Hardening | Policy engine, audit log, rate limits, README with client snippets | All acceptance criteria met |

---

## 16. Open Questions

1. **Single-user or multi-user?** v1 assumes one Google account per server instance. Multi-user needs per-client token mapping.
2. **Hosting target for HTTP mode?** For example Cloud Run, Render, Railway or self-hosted.
3. **Should the server enforce confirmation?** For example, require a `dry_run` call before a real send. Or should confirmation be left to the client UI?
4. **Markdown support in Docs append?** v1 inserts plain text. Converting Markdown to Docs styles (bold, lists) could come in v2.
5. **Attachments in v2?** They could be sourced from Google Drive file IDs, which avoids raw binary uploads through the agent.
