# Implementation Guide: Universal Productivity MCP Server

**Status:** v1 build plan  
**Date:** 2026-12-14  
**Requirements:** [problemStatement.md](./problemStatement.md)  
**Design:** [architecture.md](./architecture.md)

This document turns the problem statement into an ordered build plan: what to implement, in what order, which edge cases to handle, and how to measure that the server is done.

---

## 1. Objective

Ship a client-agnostic MCP server with exactly two tools — `send_email` and `append_to_google_doc` — over **stdio** and **Streamable HTTP**, with Google OAuth, structured errors, and server-side safety guardrails.

**Done means:** every acceptance criterion in problem statement §14 passes, and the evaluation metrics in §8 of this file meet their targets.

---

## 2. Prerequisites

| Item | Detail |
|------|--------|
| Runtime | Python 3.11+ |
| Google Cloud | Project with Gmail API + Google Docs API enabled |
| OAuth client | Desktop / installed-app credentials (loopback consent) |
| Tooling | `uv` or `pip`, `pytest`, MCP Inspector |
| Sandbox | Throwaway Gmail + a dedicated test Google Doc |
| Secrets | Never commit `.env`, client secret, or token files |

---

## 3. Repo bootstrap (Day 0)

Create the package layout from architecture §6:

```
mcp-productivity-server/
├── pyproject.toml
├── .env.example
├── vercel.json
├── api/
│   └── index.py
├── README.md
├── src/mcp_productivity/
│   ├── __main__.py
│   ├── cli.py
│   ├── server.py
│   ├── config.py
│   ├── errors.py
│   ├── models/
│   ├── tools/
│   ├── providers/
│   ├── google_auth.py
│   ├── token_store.py
│   ├── policy.py
│   ├── ratelimit.py
│   ├── sanitize.py
│   ├── docs_id.py
│   ├── mime.py
│   ├── audit.py
│   └── logging.py
└── tests/
    ├── unit/
    └── integration/
```

**`pyproject.toml` essentials**

- Package name: `mcp-productivity`
- Console script: `mcp-productivity = mcp_productivity.cli:main`
- Dependencies: `mcp[cli]`, `pydantic`, `pydantic-settings`, `google-api-python-client`, `google-auth-oauthlib`, `google-auth-httplib2`, `keyring`, `cryptography`, `bleach`, `httpx` (if needed)
- Dev: `pytest`, `pytest-cov`, `pytest-asyncio`, `ruff`

**`.env.example`** — every config key from architecture §12 with comments; empty values.

**Exit check:** `python -m mcp_productivity --help` prints transport/auth usage.

---

## 4. Implementation phases

Work in order. Do not start M4 until M3 tools work on stdio with mocks and at least one live sandbox call.

### M1 — Skeleton (stdio + discoverable tools)

| Task | Implementation notes |
|------|----------------------|
| CLI | `--transport stdio\|http`, `--port`, subcommand `auth` |
| Logging | JSON to **stderr** only; never print to stdout in stdio mode |
| FastMCP app | Register two tools with final names, descriptions, annotations |
| Stub handlers | Validate with Pydantic; return fake success or `VALIDATION_ERROR` |
| Models | Full input/output schemas matching problem statement §6 |

**Tool annotations (both):**  
`readOnlyHint=false`, `destructiveHint=false`, `idempotentHint=false`, `openWorldHint=true`

**Exit criteria**

- [ ] MCP Inspector over stdio lists exactly **2** tools
- [ ] Schemas expose all fields and constraints
- [ ] Invalid input returns structured error (`isError: true`)

---

### M2 — Google auth

| Task | Implementation notes |
|------|----------------------|
| `auth` CLI | Loopback OAuth; `access_type=offline`, `prompt=consent` first run |
| Scopes | `gmail.send` + `documents` only |
| Token store | `keyring` primary; encrypted file at `GOOGLE_TOKEN_PATH` fallback |
| `get_credentials()` | Auto-refresh; process-wide lock; map `invalid_grant` → `AUTH_REQUIRED` |
| Profile cache | Store authenticated email for MIME `From` |

**Exit criteria**

- [ ] `mcp-productivity auth` completes and persists a refresh token
- [ ] Restarted process refreshes access token without re-consent
- [ ] Tokens never appear in logs or tool output

---

### M3 — Real tools

#### 3.1 Shared error path

Implement `ToolError(error_code, message, retryable, hint)` and a single mapper to MCP `CallToolResult`.

| `error_code` | When to raise |
|--------------|---------------|
| `VALIDATION_ERROR` | Schema / business rule fail |
| `AUTH_REQUIRED` | No token / revoked refresh |
| `PERMISSION_DENIED` | Google 403, missing scope, doc outside allowlist |
| `DOC_NOT_FOUND` | Invalid / inaccessible doc ID |
| `RECIPIENT_BLOCKED` | Allowlist/blocklist deny |
| `RATE_LIMITED` | Local bucket or Google 429 |
| `UPSTREAM_ERROR` | 5xx / timeout after retries |

Upstream retries: max 3 attempts, exponential backoff (0.5s / 1s / 2s), honour `Retry-After`; never retry 400/401/403/404.

#### 3.2 `send_email`

1. Validate `to` (1–20), optional `cc`/`bcc`, subject 1–250, body 1–50_000.
2. Cap **total** recipients (`to+cc+bcc`) at 20.
3. Default `body_format="text"`; bleach HTML if `"html"`.
4. Policy: `ALLOWED_RECIPIENT_DOMAINS`, `BLOCKED_RECIPIENTS`.
5. Rate limit: default 20/hour.
6. `dry_run=true` → preview, no Gmail call.
7. Else build RFC 2822 → base64url → `users.messages.send`.
8. Return `status`, `message_id`, `thread_id`, `recipients`, `sent_at`.

#### 3.3 `append_to_google_doc`

1. Parse `document` (raw ID or Docs URL) via `docs_id.py`.
2. Validate content 1–100_000; optional `heading`, `add_timestamp`, `separator`.
3. Policy: `ALLOWED_DOC_IDS` if set.
4. Rate limit: default 60/hour.
5. `documents.get` for title / existence.
6. `dry_run=true` → preview (get allowed; no `batchUpdate`).
7. Else `batchUpdate` with append-only `insertText` at end-of-body; optional H2 style for heading.
8. **Never** emit `deleteContentRange` or `replaceAllText`.
9. Return `status`, `document_id`, `document_title`, `document_url`, `characters_appended`, `appended_at`.

**Exit criteria**

- [ ] Unit tests pass with Google mocked
- [ ] Live sandbox: one real send + one real append
- [ ] Dry run leaves inbox and doc unchanged
- [ ] Every error path returns the §6.3 contract

---

### M4 — Remote (Streamable HTTP on Vercel)

| Task | Notes |
|------|-------|
| HTTP transport | Single `/mcp` endpoint via SDK in stateless mode (`stateless_http=True`, `json_response=True`) |
| Auth | `Authorization: Bearer MCP_API_KEY`; constant-time compare; fatal if key missing at startup |
| Health | `GET /health` → `{ "status": "ok" }` (no secrets) |
| CORS | Only if `CORS_ORIGINS` set |
| Vercel ASGI | Export `create_http_app()` from `server.py`, expose `app` in `api/index.py`, rewrite `/health` and `/mcp` in `vercel.json`, bootstrap `/tmp/token.json` from `TOKEN_BLOB_B64` on cold start |

**Exit criteria**

- [ ] Custom agent connects over HTTP with bearer auth
- [ ] Missing/wrong key → HTTP 401 (not a tool error)
- [ ] Same tool handlers as stdio (no client-specific branches)

---

### M5 — Hardening + docs

| Task | Notes |
|------|-------|
| Policy + rate limits | Env-driven; empty allowlist = off |
| Audit JSONL | Hash of recipients or doc ID; no bodies/subjects/tokens |
| HTML sanitisation | Strip scripts, event handlers, non-http(s)/mailto links |
| README | Clone → auth → Cursor/Claude/HTTP snippets ≤ 15 minutes |
| Coverage | ≥ 80% on tools, policy, models, mime, docs_id |

**Exit criteria:** all acceptance criteria (§7) and evaluation targets (§8) met.

---

## 5. Module implementation checklist

| Module | Must implement | Must not |
|--------|----------------|----------|
| `cli.py` | transport selection, `auth` | Google API calls |
| `server.py` | FastMCP registration, `create_http_app()` ASGI factory, wire deps | business rules inline |
| `models/*` | Pydantic v2, JSON Schema for MCP | call Google |
| `tools/*` | validate → policy → dry_run/provider → audit | raw HTTP |
| `providers/gmail.py` | MIME send + retries | recipient policy |
| `providers/docs.py` | get + append-only batchUpdate | delete/replace |
| `providers/email_base.py` | `EmailProvider` Protocol | Gmail specifics |
| `policy.py` | allow/block/doc list/caps | I/O |
| `ratelimit.py` | per-tool sliding window | disk persistence (v1) |
| `google_auth.py` | consent, refresh, lock | tool schemas |
| `audit.py` | best-effort JSONL | log content bodies |
| `sanitize.py` | bleach allowlist | trust model HTML |
| `docs_id.py` | URL/ID parse | network |
| `mime.py` | RFC 2822 + base64url | policy |

---

## 6. Edge cases

Handle each case explicitly in code and cover with a unit test unless marked “integration”.

### 6.1 `send_email`

| # | Edge case | Expected behaviour |
|---|-----------|-------------------|
| E1 | Empty `to` | `VALIDATION_ERROR` |
| E2 | `to` has 21 addresses | `VALIDATION_ERROR` |
| E3 | `to`+`cc`+`bcc` = 21 total | `VALIDATION_ERROR` (cap 20) |
| E4 | Duplicate addresses across to/cc/bcc | Accept (Gmail dedupes) or normalize once — pick one and test; prefer normalize+dedupe within each field |
| E5 | Email with `+tag`, unicode local-part, or subdomain | Accept if RFC-valid |
| E6 | Invalid email (`not-an-email`, missing `@`) | `VALIDATION_ERROR` |
| E7 | Subject empty or > 250 chars | `VALIDATION_ERROR` |
| E8 | Body empty or > 50_000 chars | `VALIDATION_ERROR` |
| E9 | Subject/body with non-ASCII | MIME encode correctly; send succeeds |
| E10 | `body_format=html` with `<script>`, `onerror=` | Stripped; send proceeds with safe HTML |
| E11 | `body_format=html` with `javascript:` href | Link removed or href stripped |
| E12 | `reply_to` invalid | `VALIDATION_ERROR` |
| E13 | Recipient on `BLOCKED_RECIPIENTS` | `RECIPIENT_BLOCKED`, name the address |
| E14 | Domain outside `ALLOWED_RECIPIENT_DOMAINS` | `RECIPIENT_BLOCKED` |
| E15 | Allowlist unset | All domains allowed (subject to Google) |
| E16 | `dry_run=true` | Preview; **zero** Gmail API send calls |
| E17 | No token / revoked refresh | `AUTH_REQUIRED`, `retryable=false` |
| E18 | Google 429 | Retry then `RATE_LIMITED`, `retryable=true` |
| E19 | Google 5xx / timeout | Retry then `UPSTREAM_ERROR`, `retryable=true` |
| E20 | Local rate limit exceeded | `RATE_LIMITED` before calling Google |
| E21 | Concurrent sends refresh token together | Single refresh (mutex); both succeed or clean error |
| E22 | BCC-only visibility | BCC in MIME correctly; response still lists bcc array |

### 6.2 `append_to_google_doc`

| # | Edge case | Expected behaviour |
|---|-----------|-------------------|
| D1 | Raw document ID | Accepted |
| D2 | Full URL `.../document/d/<id>/edit` | ID extracted |
| D3 | URL with query (`?usp=sharing`) | ID extracted |
| D4 | Sheets/Slides/Drive folder URL | `VALIDATION_ERROR` |
| D5 | Empty / garbage `document` | `VALIDATION_ERROR` |
| D6 | Content empty or > 100_000 chars | `VALIDATION_ERROR` |
| D7 | Doc not found / not shared | `DOC_NOT_FOUND` |
| D8 | Doc exists but outside `ALLOWED_DOC_IDS` | `PERMISSION_DENIED` (not `DOC_NOT_FOUND`) |
| D9 | Missing Docs scope / 403 | `PERMISSION_DENIED` |
| D10 | `dry_run=true` | Title + preview; no `batchUpdate` |
| D11 | `heading` set | Insert text + `HEADING_2` style on that range only |
| D12 | `add_timestamp=true` | ISO-8601 UTC line before content |
| D13 | `separator=none\|newline\|horizontal_rule` | Correct prefix; default `newline` |
| D14 | Empty existing doc | Append still works at end-of-body |
| D15 | Very large existing doc | Append without rewriting prior content |
| D16 | Unicode / emoji in content | Inserted intact |
| D17 | Content looks like Markdown | Inserted as plain text (v1) |
| D18 | Parallel appends to same doc | Both append; order undefined; no delete |
| D19 | Local append rate exceeded | `RATE_LIMITED` |
| D20 | Assert batchUpdate payload | Contains no `deleteContentRange` / `replaceAllText` |

### 6.3 Transport, auth, config

| # | Edge case | Expected behaviour |
|---|-----------|-------------------|
| T1 | stdio accidental `print()` | Forbidden; break protocol — lint/review; logs → stderr |
| T2 | HTTP without `MCP_API_KEY` at startup | Process exits with clear error; do not bind |
| T3 | HTTP missing/wrong Bearer | `401` before JSON-RPC |
| T4 | HTTP valid key, invalid tool args | `200` + tool `VALIDATION_ERROR` |
| T5 | CORS unset | No permissive `*` |
| T6 | Token file missing encryption key | Fail closed; do not write plaintext |
| T7 | Audit disk full / unwritable | Tool still returns success/error; stderr warning |
| T8 | `/health` without API key | `200` ok; no token material |
| T9 | Client reconnects stdio | New process; rate limiter resets (documented) |
| T10 | Vercel cold start / read-only bundle | Decode `TOKEN_BLOB_B64` → `/tmp/token.json`; stateless HTTP avoids session loss; rate limiter is per warm instance |

### 6.4 Security / abuse

| # | Edge case | Expected behaviour |
|---|-----------|-------------------|
| S1 | Prompt-injected “email everyone” | Still subject to allowlist + rate limit |
| S2 | Agent passes private key in body | Not logged; not placed in audit |
| S3 | HTML phishing kit in body | Scripts/handlers stripped; optional link allow http(s)/mailto only |
| S4 | Doc ID from attacker prompt, allowlist on | Blocked |
| S5 | Error messages | No stack traces, no access tokens, no full MIME |

---

## 7. Acceptance criteria (implementation gate)

Mirror of problem statement §14 — all must be checked before calling v1 complete:

- [ ] `tools/list` returns exactly two tools with complete JSON schemas and descriptions
- [ ] `send_email` delivers to a real inbox and returns `message_id` + `thread_id`
- [ ] `append_to_google_doc` appends at end; existing content unchanged
- [ ] Accepts raw doc ID and full Docs URL
- [ ] `dry_run: true` has no side effects on either tool
- [ ] Every error path returns structured §6.3 body
- [ ] Works over **stdio** in Cursor and Claude Desktop with no code changes
- [ ] Works over **Streamable HTTP** from a custom agent; bearer auth enforced
- [ ] Rate limits and allowlists block when configured
- [ ] No tokens, email bodies, or doc content in logs
- [ ] README: clone → first successful tool call ≤ 15 minutes

---

## 8. Evaluation metrics

Use these to score the build objectively. Record results in a short `eval-report.md` (or CI summary) when claiming v1 done.

### 8.1 Functional correctness

| Metric | Target | How to measure |
|--------|--------|----------------|
| Tool discovery count | `= 2` | MCP Inspector / `tools/list` |
| Schema completeness | 100% of §6 fields present | Diff schemas vs problem statement |
| Live email delivery rate | 100% of N sandbox sends (N≥3) | Inbox check + `message_id` present |
| Live append success rate | 100% of N sandbox appends (N≥3) | Doc revision / content tail check |
| Append non-destruction | 100% | Snapshot hash/length of prefix before append; unchanged after |
| Dry-run side-effect rate | 0% | Mock call counts + inbox/doc unchanged |
| URL→ID parse accuracy | 100% on fixture set (≥15 cases) | Unit tests including bad URLs |
| Structured error compliance | 100% of forced failures | Each `error_code` raised once; body has `status`, `error_code`, `message`, `retryable`, `hint` |

### 8.2 Safety and policy

| Metric | Target | How to measure |
|--------|--------|----------------|
| Blocked recipient catch rate | 100% | Policy unit + integration tests |
| Allowlisted-domain enforcement | 100% when configured | Out-of-domain address rejected |
| Doc allowlist enforcement | 100% when configured | Non-listed ID → `PERMISSION_DENIED` |
| HTML script survival rate | 0% | Sanitize fixtures contain `<script>`, `on*=` |
| Secret leakage in logs | 0 events | Grep logs for token patterns / body samples after test run |
| Audit body leakage | 0 events | Parse audit JSONL; no `body`/`content`/`subject` keys with raw data |
| Rate limit trip accuracy | 100% | Burst N+1 calls; N succeed path, +1 → `RATE_LIMITED` |

### 8.3 Reliability and performance

| Metric | Target | How to measure |
|--------|--------|----------------|
| Server-side p95 latency (excl. Google) | < 50 ms validate+policy; < 3 s total excl. Google spikes | Log `total_ms` vs `google_ms` over ≥50 mocked calls |
| Upstream retry success | Documented; ≤3 attempts | Unit test fake 500 then 200 |
| Auth refresh success | ≥99% in soak with valid refresh token | Overnight local soak optional; at least 10 forced near-expiry refreshes in IT |
| HTTP auth reject precision | 100% unauthorized blocked | Wrong/missing key → 401 only |
| Process crash on stdout pollution | 0 in stdio smoke | Inspector session stays healthy |

### 8.4 Compatibility

| Metric | Target | How to measure |
|--------|--------|----------------|
| stdio clients verified | ≥2 (Cursor + Claude Desktop or Code) | Manual smoke: one send or append each |
| HTTP client verified | ≥1 custom agent SDK | Automated or scripted `tools/call` |
| Client-specific code paths | 0 | Grep codebase for `cursor`/`claude`/`openai` branches in server logic |
| Setup time (new machine) | ≤ 15 minutes | Timed dry run with README only |
| Config time in a known client | ≤ 5 minutes | Timed mcp.json / desktop config edit |

### 8.5 Quality

| Metric | Target | How to measure |
|--------|--------|----------------|
| Unit coverage (core modules) | ≥ 80% | `pytest --cov=mcp_productivity` on tools, policy, models, mime, docs_id, sanitize, errors |
| Edge-case test coverage | ≥ 90% of §6 table rows have a test | Traceability checklist |
| Lint | Clean `ruff` | CI |
| Type surface | Public functions typed | `mypy` optional but recommended on `models/`, `tools/` |

### 8.6 Scoring rubric (optional release gate)

Assign pass/fail per category; **all categories must Pass**.

| Category | Pass condition |
|----------|----------------|
| Functional | All §8.1 targets met |
| Safety | All §8.2 targets met |
| Reliability | Latency + HTTP auth + dry-run targets met |
| Compatibility | stdio≥2, HTTP≥1, setup≤15m |
| Quality | Coverage≥80%, edge cases≥90% mapped |

---

## 9. Test matrix

| Layer | Command / method | Scope |
|-------|------------------|--------|
| Unit | `pytest tests/unit -q` | Validation, policy, mime, docs_id, sanitize, errors, dry_run short-circuit, batchUpdate invariant |
| Integration | `RUN_GOOGLE_IT=1 pytest tests/integration` | Real Gmail + Docs; secrets in CI/env |
| Protocol | MCP Inspector | Both transports; list/call/schemas |
| Safety | Dedicated unit module | Blocklist, allowlist, rate limit, oversized inputs, HTML |
| Client smoke | Manual checklist | Cursor, Claude Desktop, custom HTTP agent |
| Log redaction | Post-run script | Fail if token-like strings or fixture body substrings appear in stderr capture |

**Minimum unit fixtures**

- 10+ email validation cases  
- 15+ doc ID/URL cases  
- 5+ HTML sanitisation payloads  
- 1 golden test: Docs `batchUpdate` has no delete/replace  
- 1 rate-limit burst test per tool  

---

## 10. Implementation order (suggested day plan)

| Day | Focus | Deliverable |
|-----|--------|-------------|
| 1 | Bootstrap + M1 stubs | Inspector lists 2 tools |
| 2 | M2 auth + token store | `auth` CLI works |
| 3 | `send_email` + mime + policy hooks | Mocked tests green; 1 live send |
| 4 | `append_to_google_doc` + docs_id | Mocked tests; 1 live append; non-destroy check |
| 5 | Errors, dry_run, rate limit, audit, sanitize | Edge-case suite ≥90% mapped |
| 6 | M4 HTTP + Vercel ASGI + bearer | Custom agent remote call |
| 7 | M5 README, client smoke, eval metrics | `eval-report` targets met |

---

## 11. Definition of done (v1)

The implementation is complete when:

1. Phases M1–M5 exit criteria are checked.  
2. All acceptance criteria in §7 are checked.  
3. Evaluation categories in §8.6 all **Pass**.  
4. README alone gets a new user to a successful tool call in ≤15 minutes.  
5. No known open edge case from §6 is unimplemented without an explicit “deferred” note referencing a non-goal.

---

## 12. Out of scope (do not implement in v1)

- Mail read/search/delete  
- Create/delete Docs; edit/delete existing content  
- Attachments  
- Markdown→Docs styling  
- SMTP / Outlook providers (keep `EmailProvider` interface only)  
- Multi-user OAuth / MCP OAuth 2.1 (v1.1)  
- Forced dry-run-before-send  

---

## 13. Traceability

| Problem statement | Implementation |
|-------------------|----------------|
| §3 Goals G1–G6 | §1, §4, §8 |
| §6 Tool contracts | §4 M3, §5, §6.1–6.2 |
| §6.3 Error contract | §4.3.1, §8.1 |
| §7 Transports | §4 M1/M4, §6.3 |
| §8 Auth | §4 M2, §6.3 |
| §9 Safety | §4 M5, §6.4, §8.2 |
| §10 NFRs | §8.3, §8.5 |
| §13 Testing | §9 |
| §14 Acceptance | §7 |
| §15 Milestones | §4 |

When contracts conflict, [problemStatement.md](./problemStatement.md) wins. When structure conflicts, [architecture.md](./architecture.md) wins. This file wins for **build order, edge cases, and metrics**.
