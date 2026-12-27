# MASTER AUDIT — `arena/a1809a0b-auto-anime-bot`

Audit of this exact branch vs `main` (8 commits, ~118 files, +18,250/−324 at
audit time). Every finding below was **re-verified against the source** before
being accepted; the fix status tracks this branch.

Scope note (owner direction, 2026-12): **Phase 4 of the remediation plan was
skipped** — adult-content sources stay in the product. The owner later
re-activated the security item: A2 is now implemented (see below); A1/A5
remain skipped.

| # | Finding | Severity | Status |
|---|---------|----------|--------|
| A1 | Adult-content modules/registrations ship in the source registries | **Critical** | ⏸️ skipped — owner direction (adult content stays; removal work was reverted) |
| A2 | `_fetchable_url()` lacks destination/redirect validation (SSRF) | **Critical** | ✅ fixed — `anime_sources/urlsafe.py` gate on every fetch + validated manual redirects |
| A3 | Cancelled worker calls global `terminate_all()` — kills other jobs' processes | **Critical** | ✅ fixed (Phase 1: job-scoped termination) |
| A4 | `_safe_cleanup()` deletes the work dir while futures may still run | **Critical** | ✅ fixed (Phase 1: defer-and-retry lifecycle) |
| A5 | `/selftest` + detailed `/health` exposed without auth | Medium | ✅ fixed — diagnostics-token gate: redacted summary for anonymous callers, full snapshot with `DIAGNOSTICS_TOKEN` |
| A6 | `user_site_keys()` / `effective_site_count()` filter at different stages | Medium | ✅ fixed — canonical `resolve_site_selection()` (commit `feat: canonical site selection`) |
| A7 | Restart recovery / concurrency / cancellation under-tested | Medium | ✅ closed — recovery/concurrency suite over the real DB + manager (`test_recovery_suite.py`, 7) |
| B1 | Canonical anime identity + duplicate matching | improvement | kept: `normalize_id` + ranking (documented) |
| B2 | Source-specific timeout policies | improvement | kept: per-call timeouts + `ANIME_SEARCH_DEADLINE` (documented) |
| B3 | Provider reliability scores | improvement | kept: arena health tracking (good/shaky/down) |
| B4 | Search-result caching | improvement | kept: `cached_streams` resolve cache |
| B5 | Shortlist instead of "search everything forever" | improvement | kept: deadline fan-out + user site selection |

## Phase 1 — Critical reliability (implemented)

### A3 — Job-scoped cancellation

`engines`/`encoder` previously exposed only global `terminate_all()`; the
worker's cancel path killed **every** job's aria2/ffmpeg processes. Both
modules now track registered subprocesses **per job id**
(`register_process(proc, job_id)` / `terminate_job(job_id)`), `download()`,
`download_tube()`, `download_video()` and `encode_video()` accept a
`job_id=` that tags the processes they spawn, and the job manager runs each
job in its own task (`JobManager._execute`) so:

- `cancel_job(job_id)` cancels exactly one active or queued job and
  terminates only its processes;
- `cancel_all()` exists for an explicit owner-only action;
- worker shutdown still re-queues the in-flight job (previous behaviour
  preserved);
- the global `terminate_all()` fns remain for shutdown.

Tests: `tests/test_job_processes.py` (9 tests — scoping, pass-through,
worker-survives-cancel, queued-cancel, cancel-all).

### A4 — Cleanup lifecycle

`_safe_cleanup` used to wait ≤10 s (shielded, errors ignored) then delete
the work dir anyway. Now: terminates the job's own subprocesses, waits for
the job's futures to actually finish (bounded by `CLEANUP_WAIT_SECS`,
default **180 s**), cancels cancellable leftovers, and if work is **still**
running it does NOT delete — the dir is recorded in `_PENDING_CLEANUPS` and
`_retry_cleanup` retries (60/120/300/600 s) and removes it once free.
Dirs that stay busy are reported to the owner via `errorlog`; the counter
lands in `manager.stats["cleanup_deferred"]`. `KEEP_SOURCE_AFTER_ENCODE`
still skips deletion entirely.

Tests: `tests/test_safe_cleanup.py` (5 tests — clean removal, deferral,
retry-after-finish, keep-source, process scoping).

### Split validation + truthful persistence (same phase)

- `split_video()` now checks the ffmpeg exit code (raises with the stderr
  tail), deletes stale `*.partNNN` files from earlier attempts, and rejects
  empty/oversized/zero-part results; `upload_media()` re-validates every
  part size before sending. Tests: `tests/test_split_video.py` (7).
- `_persist_job()` returns success/failure; on failure it flags
  `job.extra["persist_failed"]`, counts `stats["persist_errors"]`, alerts
  the owner, and the user-visible queued card carries a "not durable"
  warning (`anime._queued_card_note`). `_mark_persisted`/`_drop_persisted`
  count failures instead of swallowing them at debug level. Tests:
  `tests/test_queue_persistence.py` (5).

Still open in this area: duplicate-safe crash recovery (per-quality durable
upload state) — planned with the Phase 2 upload-verification work.

## Phase 2 — Download/upload pipeline (implemented)

### Encoding output validation

`encode_video` no longer treats ffmpeg exit 0 as success: the output is
probed (`probe_media`, ffprobe-or-ffmpeg fallback) and
`validate_encode_output` checks size, duration, the presence of a video
stream, the resolution against the profile (±2 px odd-height padding,
respecting the scale filter's never-upscale policy `min(ih, height)`) and
truncation against the source duration. Invalid outputs are deleted and the
quality is marked failed with the reason — successful qualities are never
corrupted by a failed sibling. The probed output meta (codec/resolution)
rides along in the result. Tests: `tests/test_encode_validation.py`
(12, incl. a real-ffmpeg encode integration test that skips when the
binary is unavailable).

### Upload verification + publishing consistency

`_verify_upload_response()` validates every Telegram upload response
(message must exist and carry an id) before it is trusted;
`JobManager._register_upload()` marks a quality available **only** when
both the response is valid AND `db.save_file` succeeded — a storage write
failure now means the quality is *not* added to the deep-link card, is
shown as a failed row ("uploaded but not indexed"), increments
`stats["persist_errors"]` and appends a card warning. The completion
record `db.mark_uploaded` now lists **only** the qualities that really
landed (was: every requested profile) and its own failure is reported to
the owner instead of silently swallowed. OG upload responses are validated
the same way. Which upload path succeeded is recorded per quality
(`via`: bot / user-session / session→bot). Tests:
`tests/test_upload_verification.py` (11).

### Duplicate-safe recovery (idempotent uploads)

Each quality gets a durable intent row (`message_id=0`) before upload; a
recovered re-run skips any quality whose row already carries a real
message id — so a crash after upload no longer produces duplicate channel
files or double publishing.

### Progress model + LivePanel robustness

The shared progress card now always shows the job id, elapsed time and an
ETA whenever the overall percent is between 5–95 (no fake precision at the
edges), plus up to two warning lines (`job.extra["warnings"]` — encode
failures, upload failures, storage failures). `edit_card` returns success
and respects Telegram `FloodWait` (waits ≤30 s and retries once);
`LivePanel` detects dead edits (deleted panel message) and moves itself to
a fresh message (max 2 recreates), and a failed edit's content is retried
on the next update so a stage transition is never lost. Cancellation
during a pending update still propagates untouched. Tests:
`tests/test_livepanel.py` (8).

### Disk safety

`_check_disk` (config `MIN_FREE_MB`, default 512) runs before download and
again before encoding; jobs fail fast with a clear error instead of
filling the disk. Tests cover low/high/error paths.

Still open in Phase 2's scope: per-quality `Range` resume inside the
engines (engines already resume via aria2 `--continue`), and live provider
verification remains impossible in the sandbox (no egress to the anime
sites — E2E live stages report SKIP; no live upload verification was
performed or claimed).

## Phase 3 — Manga/manhua pipeline (implemented)

### Builder correctness

`build_cbz` consumed its iterable **twice** (`len(list(...))` for the
total, then the write loop over the same object) — with a generator input
that silently produced an **empty** CBZ. Both builders now materialize the
page list exactly once (`_as_page_list`), so generator inputs work and
progress totals are exact for long chapters (one tick per page, final
pct == 100). Corrupt pages are skipped and counted; the returned count is
the number of pages that really shipped. Tests:
`tests/test_manga_build.py` (17).

### Output validation

New `_validate_chapter_file()` verifies the built file before it is
declared good: exists, ≥1 KB, `%PDF-` magic for PDFs, openable zip with
entries for CBZs. `build_chapter` also converts builder exceptions into a
clean `ok=False` error (reported through the job's failure card) instead
of leaking a raw exception, and the `.pages` disk spool is removed in a
`finally` — it can no longer leak when the build blows up.

### Missing/incomplete chapters

`build_chapter` reports `skipped` alongside `pages`; a chapter missing
more than 25% of its pages fails with "incomplete chapter: N/M pages
failed to download" instead of shipping a broken file. The skip count is
surfaced on the delivered card ("N pages (M skipped)") and the manga
upload response is now verified (`messages[-1].id > 0`) before the
"✅ Chapter sent" card — an unverifiable upload raises instead of
pretending success.

### Page download guards

`fetch_pages` dedupes page URLs (order preserved) and caps the list at
`MANGA_MAX_PAGES` (default 200) so a runaway scraper cannot fill the disk.
`_download_image` now rejects non-200 responses, non-image content types
(image/* or application/octet-stream only) and pages over
`MANGA_MAX_PAGE_MB` (default 20) — corrupt-image rejection in the builders
stays as the last line. Concurrency (semaphore 6) and disk spooling were
already in place and are now regression-covered.

## Phase 5 — Rich UI shared layer (implemented, improve-only)

### Registry-truthful counts

`home_card` claimed "146 sites / 5 qualities / 14 styles" as literal
strings. All three now come from the live registries
(`stats["anime_sites"]` via `arena_site_count()`, `len(QUALITIES)`,
`len(dataset.POSTERS)`); a registry change can no longer leave the home
card lying. Tests assert the computed numbers and that the hard-coded
"146 sites" string is gone.

### One shared component layer

All remaining inline `<h3>` job cards were moved onto the shared
`cards.py` builders (no behavior removed): job-failed, job-cancelled,
user-session-needed, uploaded-log, chapter-sent (tracker's "New episode
found" too). New shared components (additions only):
`error_card(title, message, hint=)` — consistent ❌ card with a next-step
hint (the job-failure card now tells the user their other jobs were not
affected); `empty_state_card(title, what, hint)`; `status_line(ok, text)`
for 🟢/🔴 indicators. Search results with zero matches now render a
helpful empty state ("Try the original Japanese title, fewer words…")
instead of an empty results table.

Escaping is uniform: user/episode/query strings pass through `escape()`
at every new call site (tests cover `<script>`-style payloads). All cards
still render via richgram's native rich message with the classic-HTML
fallback in `send_card`/`edit_card` untouched. Tests:
`tests/test_ui_cards.py` (10).

## Phase 6 — Command + callback audit (implemented)

The complete matrix lives in **`COMMAND_AUDIT.md`** (every command, alias,
handler, permission, callback, state and result — verified against the
source). Key fixes:

- **`/cancel` is now connected to the job manager** (the audit's named
  issue): it clears pending input and stops broadcasts as before, AND
  cancels the caller's active + queued download jobs; `/cancel <job_id>`
  targets one job (own job for users, any job for admins/owner — checked
  inside the handler); the progress card carries a ⏹ Cancel job button
  (`jcancel:{job_id}`) with ownership enforced in the callback; help text
  updated; the meaning change is documented here and tested.
- `JobManager.jobs_for_user(user_id)` / `get_job(job_id)` —
  ownership-scoped job lookups backing the new cancel surface.
- Regression tests prove: every registered command maps to a callable
  handler in the handlers package (54 commands incl. aliases), every
  button head has a router branch, `adm:*`/`own:*` enforce permissions
  server-side against a non-privileged user, unknown/expired callbacks
  answer politely. Tests: `tests/test_command_audit.py` (14).

## A6 — One canonical site selection (fixed)

`_searchable_universe()` applies the adult policy in exactly one place;
`resolve_site_selection(user_id)` layers user selection → `ANIME_SITES`
pin → disabled list → universe pruning and returns
`(site_keys, searchable_total, effective_count)`. `user_site_keys()` and
`effective_site_count()` delegate to it, so they can no longer diverge.
`search_anime` scopes `site_keys` to the arena provider only (legacy
providers are searched unfiltered — regression-tested). Stale DB keys
and crafted callbacks cannot select sites outside the universe.
Tests: `tests/test_site_selection.py` (10).

## A2 — outbound URL / redirect hardening (implemented)

`anime_sources/urlsafe.py` gates every outbound fetch: public-destination
validation (IP literals + DNS resolution), no credential URLs, and manual
redirect following with per-hop re-validation in `arena_sites._request`,
manga page downloads and the http/curl_cffi stream engines. Policy blocks
are never retried. Residual documented risk: resolve→connect rebinding
race; aria2c/ytdlp subprocess engines run their own stacks. Details in
`SECURITY_AUDIT.md`. Tests: `tests/test_url_safety.py` (27),
`tests/test_stream_url_guard.py` (5).

## A5 — diagnostics auth (fixed)

`/health`, `/ready`, `/selftest` serve a redacted summary to anonymous
callers (ok/status/uptime/heartbeat — same HTTP status codes, so the
Render `/health` monitor keeps working); the full snapshot (components,
resources, app, watchdog, keepalive, boot self-test detail) requires a
valid `DIAGNOSTICS_TOKEN` (Bearer header or `?token=`, constant-time
compared). A wrong token is a loud 401. `/live`, `/ping`, `/` stay
public/minimal. Request logging redacts `token=` values. Tests:
`tests/test_diagnostics_auth.py` (9).

## A7 — Recovery regressions (closed)

`tests/test_recovery_suite.py` drives the real `JobManager` against a
real `Database` file: queued/running/cancelled restart semantics, unreadable
payloads dropped, full payload-field preservation, failing jobs never
blocking or corrupting concurrent ones, the worker loop surviving a
failure, and failed jobs never re-queued after restart. The suite exposed
and fixed a real gap: `recover()` now atomically claims each row
(queued → running via `claim_queued_job`) and skips rows already held by
the current process, so repeated recovery can no longer duplicate jobs.

---

## Verification gates (must pass before merge)

- `pytest -q` — full suite green
- `ruff check .` — clean
- `python scripts/selfcheck.py` — all checks pass
- `python scripts/e2e_test.py` — all offline checks pass (live-network
  stages report SKIP when the sandbox has no egress)
