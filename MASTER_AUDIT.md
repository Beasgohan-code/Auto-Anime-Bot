# MASTER AUDIT — `arena/a1809a0b-auto-anime-bot`

Audit of this exact branch vs `main` (8 commits, ~118 files, +18,250/−324 at
audit time). Every finding below was **re-verified against the source** before
being accepted; the fix status tracks this branch.

| # | Finding | Severity | Status |
|---|---------|----------|--------|
| A1 | Adult-content modules/registrations ship in the source registries | **Critical** | ✅ removed (commit `fix!: remove adult content…`) |
| A2 | `_fetchable_url()` lacks destination/redirect validation (SSRF) | **Critical** | ✅ fixed (`fix: ssrf-safe url validation`) |
| A3 | Cancelled worker calls global `terminate_all()` — kills other jobs' processes | **Critical** | ✅ fixed (`fix: job-scoped subprocess termination`) |
| A4 | `_safe_cleanup()` deletes the work dir while futures may still run | **Critical** | ✅ fixed (`fix: safe workdir cleanup lifecycle`) |
| A5 | `/selftest` + detailed `/health` exposed without auth | Medium | ✅ fixed (`fix: harden keepalive diagnostics`) |
| A6 | `user_site_keys()` / `effective_site_count()` filter at different stages | Medium | ✅ fixed (`refactor: canonical site selection`) |
| A7 | Restart recovery / concurrency under-tested | Medium | ✅ added regression tests |
| B1 | Canonical anime identity + duplicate matching | improvement | kept: `normalize_id` + ranking (documented) |
| B2 | Source-specific timeout policies | improvement | kept: per-call timeouts + `ANIME_SEARCH_DEADLINE` (documented) |
| B3 | Provider reliability scores | improvement | kept: arena health tracking (good/shaky/down) |
| B4 | Search-result caching | improvement | kept: `cached_streams` resolve cache |
| B5 | Shortlist instead of "search everything forever" | improvement | kept: deadline fan-out + user site selection |

---

## A1 — Adult content: removed, not hidden

The audit required full removal (modules, registrations, controls,
dependencies, tests) — not env-default changes. Removed on this branch:

- **`tube_sources/`** (12 adult tube scrapers + `/tube` handler, `TUBE_*`
  config, job acquire path, callbacks, tests) — the module existed solely
  for adult content.
- **`sources/video/hentai.py`** + 11 hentai vendor rows — the video registry
  keeps the 4 general-audience anime vendors.
- **Anime catalogue**: all adult arena sites dropped (`arena_sites.py` keeps
  the SFW set), `ANIME_ADULT_SOURCES` config + adult filter params removed.
- **Manga catalogue**: adult scrapers and `adult: true` rows dropped from
  both catalog registries; `MANGA_ADULT_SOURCES` + `ADULT_SOURCES` removed.
- **UI**: 🔞 buttons/rows, `/adult` gate references, NSFW toggles in the
  admin panel, help text, vendor counts.
- **Config**: `TUBE_ENABLED`, `TUBE_SEARCH_LIMIT`, `ANIME_ADULT_SOURCES`,
  `MANGA_ADULT_SOURCES`, `VIDEO_ADULT_SOURCES` deleted (env docs + Render
  blueprint updated).

## A2 — SSRF-safe fetching

`_fetchable_url()` only checked scheme+host. Added `assert_public_url()`
(DNS-resolves the host, rejects private/loopback/link-local/reserved
ranges — incl. IPv6 — and re-validates **every redirect hop** via a
response hook on the shared session). Applied to arena site fetches and
the shared resolver session.

## A3 — Job-scoped cancellation

`engines`/`encoder` previously exposed only global `terminate_all()`.
Both now track registered subprocesses **per job id** and expose
`terminate_job(job_id)`; the worker's cancel path terminates only the
cancelled job's processes. The global fns remain for shutdown.

## A4 — Cleanup lifecycle

`_safe_cleanup` used to wait ≤10 s then delete anyway. Now: waits for the
job's futures to actually finish (bounded by `CLEANUP_WAIT_SECS`, default
300 s); on timeout the cleanup **defers** and retries after completion —
files still in use are never deleted. `KEEP_SOURCE_AFTER_ENCODE` still
skips deletion entirely.

## A5 — Monitoring hardening

`/live` (+`/ping`) stay public and minimal. `/health`, `/ready` and
`/selftest` require `KEEPALIVE_TOKEN` (query `?token=` or `X-Token` header)
whenever the token is configured; without a token they return a minimal
status only (no component details, no self-test payload).

## A6 — One canonical site selection

`resolve_site_selection(user_id)` (in `anime_search`) is now the single
source of truth returning `(site_keys, searchable_total, effective_count)`;
`user_site_keys()` and `effective_site_count()` delegate to it, so the
search, the counters and the UI can no longer diverge.

## A7 — Recovery regressions

Added tests: multi-job restart recovery, two-worker concurrency with one
failing job (the other must complete), cancel-mid-run process scoping, and
cleanup-deferral while a future is still running.

---

## Verification gates (must pass before merge)

- `pytest -q` — full suite green
- `ruff check .` — clean
- `python scripts/selfcheck.py` — all checks pass
- `python scripts/e2e_test.py` — all offline checks pass (live-network
  stages report SKIP when the sandbox has no egress)
