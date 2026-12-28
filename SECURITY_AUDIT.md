# SECURITY AUDIT — actual behavior at HEAD

## Permission model (verified server-side)

- Commands: banned users blocked (`common.gate` → `db.is_banned`),
  allowlist enforced when `ALLOWED_USERS` is set, force-sub gate for
  content commands. Admin commands check `_require_admin` **inside** the
  handler; owner commands check `is_owner` **inside**. Hiding buttons is
  never the only guard.
- Callbacks: every route passes `gate_callback`; `adm:*` → admin check,
  `own:*` → owner check inside the handlers; `jcancel:{id}` enforces job
  ownership (own job, or admin). Regression-tested with a
  non-privileged user.
- `/cancel <job_id>`: non-admins may only cancel their own jobs (checked
  inside the handler against the persisted job owner).

## Secrets & diagnostics

- No tokens, session strings, API IDs or credentials are logged or placed
  in cards; error reports (`errorlog.report_error`) send exception type +
  message + short context only (job title/chat id/user id), never raw env
  values.
- Logs: workdirs and job ids only; no user content dumps.

## Deferred by owner direction (Phase 4 skipped)

These two findings from `MASTER_AUDIT.md` were explicitly deferred and
must not be re-introduced without direction:

1. ~~SSRF / URL validation~~ — **implemented** (owner re-activated the
   item); see "Outbound URL / redirect hardening" below.
2. ~~Diagnostics endpoints~~ — **fixed** (owner re-activated via the
   "full audit and fix" direction); see "Diagnostics auth" below.

## Error reporting loop safety (Phase 2 era, verified)

- `report_error` dedupes (120 s per signature), rate-caps (20/min),
  guards re-entrancy (`_reporting`), never reports into the owner's own
  chat, and never raises into the original operation. Persistence and
  cleanup failures route through it without recursion.

## Idempotency & data integrity

- Per-quality durable intent rows + verified upload responses prevent
  duplicate publishing after a crash (Phase 2).
- Completion state (`mark_uploaded`) lists only verified qualities.

## Outbound URL / redirect hardening (A2 — implemented)

`anime_sources/urlsafe.py` is the single gate for outbound fetches:

- `assert_public_url(url)` — well-formed http(s) only, no embedded
  credentials, host must be a public IP literal or a name whose DNS
  resolutions are ALL public (blocks `127.0.0.1`, `10/8`, `172.16/12`,
  `192.168/16`, `169.254.169.254` metadata, `100.64/10`, ULA/link-local
  v6, multicast, localhost-style names, unresolvable hosts).
- `follow_redirects(start, hop_fn)` — redirects are followed MANUALLY,
  every hop re-validated; >5 hops or one non-public hop stops the chain
  (non-public raises `UnsafeUrlError` so callers can distinguish policy
  blocks from transient faults and never retry them).
- `anime_sources/arena_sites._request` (every site adapter) gates the
  start URL, follows redirects manually, and treats a blocked hop as a
  hard failure (no retry).
- `autoanime/services/manga.py::_download_image` gates every page URL.
- `autoanime/services/engines.py::_download_streaming` (http/curl_cffi
  engines) gates the start URL and follows redirects manually with a
  persistent session (cookies preserved across hops).
- Known residual risk (documented, not closed): the resolve→connect
  race (DNS rebinding between validation and connection) is not fully
  eliminated — closing it requires pinning the resolved IP onto the
  socket, which `requests`/`httpx`/`curl_cffi` transports do not
  expose. aria2c/ytdlp subprocess engines run their own network stacks
  and are not hop-gated.
- Tests: `tests/test_url_safety.py` (27) + `tests/test_stream_url_guard.py`
  (5). Download-mechanics tests stub the gate to use their loopback
  fixtures (`tests/test_engines.py`, `tests/test_download_fixes.py`).

## Diagnostics auth (A5 — implemented)

`DIAGNOSTICS_TOKEN` gates the detailed keepalive endpoints: anonymous
callers get a redacted summary with unchanged status codes (uptime
monitors unaffected), valid tokens get the full snapshot, wrong tokens
get 401. Token comparison is constant-time; request logs redact
`token=`. Tests: `tests/test_diagnostics_auth.py` (9).

## Secret scrubbing in error reports (implemented)

`errorlog._scrub()` redacts credential-shaped substrings from every
owner error card — exception text, tracebacks and context values:
Telegram bot tokens (`\d+:[token]`), `KEY=value` secrets (BOT_TOKEN,
API_HASH, API_ID, DATABASE_URL, SESSION, PASSWORD, TOKEN, SECRET,
API_KEY, AUTH_TOKEN), and 40+ char base64-ish runs (session strings).
Normal text, URLs and short ids pass through untouched. Tests:
`tests/test_secret_scrub.py` (7).

## Per-user search rate limiting (implemented)

`autoanime/services/ratelimit.py` — sliding-window limiter (per key,
default 8 searches/min/user via `SEARCH_RATE_LIMIT`, 0 disables).
Denied attempts never consume or extend the window (no lock-out
escalation); the over-limit card shows the retry-after seconds. Wired
into both search fan-out entry points (`anime` and `manga`
`search_and_show`) BEFORE any provider work. Tests:
`tests/test_rate_limit.py` (8).

## Test coverage (security-relevant)

- `tests/test_command_audit.py` — server-side admin/owner enforcement,
  job-cancel ownership, unknown-job handling.
- `tests/test_job_processes.py` — cross-job process isolation.
- `tests/test_upload_verification.py` — unverified responses and storage
  failures can't mark a quality available.
- `tests/test_queue_persistence.py` — persistence failures can't be
  presented as durable.
