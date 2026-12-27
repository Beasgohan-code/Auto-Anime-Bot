# MASTER AUDIT — `arena/a1809a0b-auto-anime-bot`

Audit of this exact branch vs `main` (8 commits, ~118 files, +18,250/−324 at
audit time). Every finding below was **re-verified against the source** before
being accepted; the fix status tracks this branch.

Scope note (owner direction, 2026-12): **Phase 4 of the remediation plan was
skipped** — adult-content sources stay in the product and A2/A5 (URL
validation, diagnostics auth) are deferred with it. A1/A6/A5 statuses below
reflect that direction.

| # | Finding | Severity | Status |
|---|---------|----------|--------|
| A1 | Adult-content modules/registrations ship in the source registries | **Critical** | ⏸️ skipped — owner direction (adult content stays; removal work was reverted) |
| A2 | `_fetchable_url()` lacks destination/redirect validation (SSRF) | **Critical** | ❌ open — deferred with the skipped Phase 4 |
| A3 | Cancelled worker calls global `terminate_all()` — kills other jobs' processes | **Critical** | ✅ fixed (Phase 1: job-scoped termination) |
| A4 | `_safe_cleanup()` deletes the work dir while futures may still run | **Critical** | ✅ fixed (Phase 1: defer-and-retry lifecycle) |
| A5 | `/selftest` + detailed `/health` exposed without auth | Medium | ❌ open — deferred with the skipped Phase 4 |
| A6 | `user_site_keys()` / `effective_site_count()` filter at different stages | Medium | ❌ open |
| A7 | Restart recovery / concurrency / cancellation under-tested | Medium | ✅ partially closed (Phase 1 tests); persistence-recovery tests still to come |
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

## A2 / A5 — skipped phase (owner direction)

`_fetchable_url()` still validates scheme+netloc only, and `/selftest`,
`/health`, `/ready` remain unauthenticated. Both were scheduled for Phase 4,
which the owner explicitly skipped; do not re-introduce without direction.

## A7 — Recovery regressions

Phase 1 added cancellation/recovery-adjacent tests (multi-job cancel
scoping, queued-cancel skip, cancel-all, cleanup deferral). Still to come
with Phase 2: restart-recovery regression suite over the persistent queue
and worker-concurrency tests with a failing job.

---

## Verification gates (must pass before merge)

- `pytest -q` — full suite green
- `ruff check .` — clean
- `python scripts/selfcheck.py` — all checks pass
- `python scripts/e2e_test.py` — all offline checks pass (live-network
  stages report SKIP when the sandbox has no egress)
