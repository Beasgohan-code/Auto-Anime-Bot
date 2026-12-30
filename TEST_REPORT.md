# TEST REPORT — full validation (Phase 7)

Environment: sandbox, no Telegram credentials, no egress to the anime
sites. All results below are **unit/integration/mock-E2E** evidence; live
provider checks and real Telegram uploads were NOT performed (none were
possible) and are never claimed.

## Gates at HEAD (commit `2639e73` + docs)

| Gate | Command | Result |
|---|---|---|
| Full suite | `.venv/bin/python -m pytest -q` | **523 passed**, 1 warning, ~79 s |
| Lint | `.venv/bin/python -m ruff check .` | all checks passed |
| Selfcheck | `.venv/bin/python scripts/selfcheck.py` | 91/91 passed |
| Mock E2E | `.venv/bin/python scripts/e2e_test.py` | 46/46 checks, 2 offline skips (live stages SKIP: no egress) |

## Category coverage (audit requirement → tests)

1. Command registration & dispatch — `test_command_audit.py` (map sanity, callable handlers)
2. Callback routing & permissions — `test_command_audit.py` (router heads, adm/own enforcement, jcancel ownership)
3. Rich UI formatting & fallback — `test_ui_cards.py`, `test_formatting.py`, emoji-catalogue gate
4. Anime search & provider selection — `test_arena_anime.py`
5. Source registry consistency — `test_sources.py`, `test_manhua_integration.py` (catalogue counts)
6. URL validation & redirect security — **deferred** (Phase 4 skipped by owner direction)
7. Download engine selection & fallback — `test_engines.py`, `test_download_fixes.py`
8. Download cancellation & retries — `test_job_processes.py` (job-scoped terminate, cancel active/queued/all)
9. FFmpeg encoding & validation — `test_encode_validation.py` (12, incl. real-ffmpeg integration test)
10. File splitting & upload — `test_split_video.py`, `test_upload_verification.py`
11. Partial upload recovery — `test_upload_verification.py` + intent-row idempotency logic in `jobs.py`
12. Episode publishing & deep links — `test_mock_flow.py` (channel post, deep-link buttons), `test_deeplink.py`
13. Manga page downloads — `test_manga_build.py` (guards, dedupe/cap)
14. PDF & CBZ generation — `test_manga_build.py` (17: generators, corrupt pages, totals, validity)
15. Live progress transitions — `test_livepanel.py` (8), staged manga progress tests
16. Job queue persistence — `test_queue_persistence.py`
17. Crash recovery & idempotency — intent-row + recovered-skip logic (Phase 2); full restart-recovery suite still to extend
18. Concurrent workers — single-worker test coverage; multi-worker stress not added
19. Owner/admin access control — `test_command_audit.py`, `test_engines.py` admin views
20. Health server security — **deferred** (Phase 4 skipped)
21. Cleanup & shutdown — `test_safe_cleanup.py` (5)
22. General-audience-only enforcement — **deferred** (Phase 4 skipped; adult registries retained by owner direction)

## Test count history on this branch

`204` (baseline `a95ec76`) → `231` (Phase 1) → `265` (Phase 2) → `282`
(Phase 3) → `292` (Phase 5) → `306` (Phase 6) → `368` (+/cancel DB,
smoke suite, home-card fix) → `380` (database hardening) → **389**
(live search board) → `399` (canonical site selection) → `431`
(outbound URL/redirect hardening) → `446` (search cache + stats) → `449` (shared cache, manga parity) → `456` (recovery suite;
recover() claim hardening) → `465` (grouped live results table,
reference UI tgui renderer ported) → `474` (A5 diagnostics auth) → `481` (secret scrubbing in error reports) → `489` (per-user
search rate limiting) → `494` (live-table corrections) →
`505` (LIVE ENCODE ENGINE panel, parallel encodes) → `509`
(parallel uploads, per-file session fallback) → `513` (reference UI-style
search status) → **523** (honest no-results, medal table, /stats system
strip) at HEAD.

## Honest limitations

- No live Telegram upload verification (no BOT_TOKEN/API_ID in sandbox).
- No live provider verification (egress blocked); E2E live stages SKIP.
- The real-ffmpeg encode test exercises an actual x264 encode + probe +
  validation round-trip when the binary is present (it is, in this
  sandbox) and skips cleanly where it is not.
- Multi-worker concurrency and full restart-recovery matrices remain the
  thinnest areas (A7 partially closed).
