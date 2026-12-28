# PIPELINE AUDIT — actual behavior at HEAD

Documents the real download → encode → upload → publish lifecycle as
implemented (not planned). Phase numbers refer to `MASTER_AUDIT.md`.

## Lifecycle

```
enqueue → persist (durable queue row) → worker picks up → per-job task
→ _check_disk → resolve/download (engine fallback chain)
→ validate source → encode per quality → validate_encode_output
→ thumbnail → upload → verify response + persist file row (per quality)
→ done card → announcements (mapped/main/log channels) → mark_uploaded
→ complete → cancel/finish → _safe_cleanup (defer-and-retry)
```

## Queue & persistence (Phase 1)

- `enqueue` writes a durable row first (`_persist_job` → `db.save_queued_job`);
  on DB failure the job is flagged `persist_failed`, `stats["persist_errors"]`
  increments, the owner is alerted and the user-visible queued card carries a
  "not durable" warning — a memory-only job is never presented as durable.
- State transitions: `queued → running → (done|failed)`, with
  `queued` re-write on shutdown-cancel. Restart recovery re-queues `queued`
  rows and resets stale in-flight rows (`recover`).
- Worker: each job runs in its own task (`_execute`) — one failing job can
  never kill the worker loop; cancellation of one job leaves the loop alive.

## Cancellation (Phase 1 + Phase 6)

- Every spawned subprocess is tagged with its job id
  (`register_process(proc, job_id)` in `engines`/`encoder`; the aria2 CLI
  engine is the process-spawning download path; `encode_video` tags its
  ffmpeg). `terminate_job(job_id)` kills exactly that job's processes.
- `cancel_job(job_id)` cancels one active job (terminates its processes,
  sends the ⏹️ card, drops or re-queues the persisted row depending on
  cancel reason) or one queued job (skipped before execution).
- **Cancellation is durable**: `cancel_job`/`cancel_all` write
  `status='cancelled'` to the persistent queue row BEFORE stopping the
  task/worker. Restart recovery re-queues only `'queued'` rows,
  `reset_stale_jobs` resets only `'running'` rows, and `recover()` purges
  `'cancelled'` rows — a cancelled job can never resurrect after a
  restart (regression-tested in `tests/test_cancel_persistence.py`).
- `cancel_all()` exists for owner-level "stop everything"; `terminate_all()`
  remains for shutdown only.
- User surface: `/cancel [job_id]` + the ⏹ Cancel job button on every
  progress card (`jcancel:{id}`, ownership enforced in the callback).

## Download reliability

- Engine chain from `order_for(url, kind)`: yt-dlp → aria2 (rpc/cli) →
  curl_cffi/http → ffmpeg_hls → you_get/wget2/axel/nm3u8dl-re; per-engine
  failure recording (`engines.record`) and health stats surfaced on
  `/engines` + the owner panel.
- `download()` forwards `job_id` so spawned processes are job-scoped.
- Cancellation: a cancelled job's running engine dies via `terminate_job`
  (in-process engines observe the task cancellation).
- Known limitation (unchanged by design): yt-dlp runs in-process; its
  executor thread cannot be force-killed — the cleanup lifecycle protects
  its workdir instead (Phase 1 A4), and its downloads are bounded by
  socket timeouts.

## Encoding (Phase 2)

- `build_ffmpeg_cmd` scale policy: `scale=-2:'trunc(min(ih,{height})/2)*2'`
  — **never upscales**; output validation honours this (smaller output from
  a smaller source is expected; failing to downscale a larger source is an
  error).
- `validate_encode_output`: size ≥ 1 KB, duration > 0.2 s, video stream
  present, resolution vs profile (±2 px odd-height padding; downscale
  failure detected when the source was larger), truncation vs source
  duration (< 50% fails). Invalid outputs are deleted and the quality is
  marked failed with the reason; other qualities continue unaffected.
- Encode failures are appended to `job.extra["warnings"]` and shown on the
  progress card; the completion record only lists verified qualities.

## Upload & splitting (Phase 1 + Phase 2)

- `split_video` checks the ffmpeg exit code (raises with stderr tail),
  removes stale `*.partNNN` from earlier attempts, rejects empty/oversized
  parts and a zero-part result; `upload_media` re-validates each part size
  right before sending.
- Telegram upload responses are verified (`_verify_upload_response`:
  message exists + real id) before any DB write; `JobManager._register_upload`
  marks a quality available only when the response is valid AND
  `db.save_file` succeeded ("uploaded but not indexed" otherwise).
- The per-quality upload path records which mode succeeded (`via`: bot /
  user-session / session→bot).
- OG (original file) uploads validate their response the same way.

## Publishing & recovery (Phase 2)

- Deep-link buttons are built from `available_indices` — only qualities
  that landed; the completion row `db.mark_uploaded` stores only the
  verified keys.
- Idempotent recovery: a durable intent row (`message_id=0`) is written
  before each upload; a recovered re-run skips qualities whose row already
  has a real message id — no duplicate channel files, no double publish.
- `mark_uploaded` failure is counted + owner-reported, with a card warning.

## Cleanup (Phase 1 A4)

- `_safe_cleanup`: terminate the job's own subprocesses → wait for the
  job's futures up to `CLEANUP_WAIT_SECS` (default 180) → cancel
  cancellable leftovers → if still busy, **defer** (recorded in
  `_PENDING_CLEANUPS`, retried at 60/120/300/600 s, owner-alerted when
  abandoned). A work dir in use is never deleted.
- `KEEP_SOURCE_AFTER_ENCODE=true` skips deletion entirely.
- Disk safety: `_check_disk` (MIN_FREE_MB, default 512) before download
  and before encode.

## Manga pipeline (Phase 3)

- `fetch_pages`: order-preserving URL dedupe + `MANGA_MAX_PAGES` cap (200).
- `_download_image`: non-200 / non-image content-type / >MANGA_MAX_PAGE_MB
  (20) rejection; semaphore concurrency 6; disk spooling to `.pages/`.
- Builders materialize their iterable exactly once (generator-safe);
  corrupt pages skipped + counted.
- `build_chapter`: >25% missing pages → "incomplete chapter" failure;
  output validated (`%PDF-` magic / zip integrity) before success; spool
  removed in `finally`; the upload response is verified before the
  "✅ Chapter sent" card; skipped counts shown on the delivered card.
