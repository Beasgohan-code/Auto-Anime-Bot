# Audit Report — Pass 6

Scope: full test suite, ruff, selfcheck, live anime/tube health checks, import
compile check, plus a manual pass over the web app, provider registry, search,
download engines, upload pipeline and UI cards.

## Findings and fixes

| Area | Finding | Fix |
|---|---|---|
| Web API | `/api/search/anime` called the async `search_anime` without `await`, so it always returned an empty/error payload; `/api/search/manga` also needed coroutine handling | awaited both, serialized dict/object rows, added `source` filter and source badges |
| Web API | `/api/health` hardcoded `tube_count = 12` | dynamic counts: tube registry, anime providers, arena site count, manga sources; added `/api/sources` |
| Web UI | landing page advertised paid plans / Telegram Stars and hardcoded counts; templates were minimal | removed paid-plan copy, rewrote index/search/dashboard as dark responsive UI with dynamic chips, source filter, badges |
| Providers | `get_provider("consumet"/"aniwatchapi")` imported a non-existent `RemoteSource` class | import the real `ConsumetSource` / `AniwatchApiSource` classes |
| Providers | only 5 live anime providers registered; AnimeHeaven adapter was only reachable through the arena catalogue | added a dedicated `animeheaven` provider on the verified arena adapter (AniTaku and AnimeKaizoku were probed and rejected: no playable stream), registered in `SOURCE_NAMES`, `SOURCE_CYCLE`, `ANIME_SOURCES` |
| Search | results were only deduped by exact id; no cross-source grouping metadata; single-source filter only | annotate cross-source groups (`sources`, `source_count`), keep every playable hit, accept comma-separated source lists, keep relevance ranking and caching |
| Tube | 12 tube sources; several requested sites were unprobed | live-probed candidates and added 6 working sources: `hanime1`, `hentaiworld`, `hentaibros`, `hentaisea`, `hentaimoon`, `hentaimama` (18 total), with offline parser tests and `EXPECTED_TUBE` |
| Tube | `hentaimama` resolve picked a sidebar recommendation's snapshot `.webp` | follow the episode link matching the series slug, unescape JSON-escaped iframe markup, restrict embed parsing to real mp4 hosts |
| Engines | `order_for()` put yt-dlp first for tube pages and generic pages, contradicting the yt-dlp-last preference | yt-dlp moved to the end of every branch, including overrides and sample orders; added invariant test |
| Engines | transient direct-download failures had no retry | one retry with backoff for `curl_cffi` and `http`; clear per-engine error summary retained |
| Upload | Original upload skipped the thumbnail; MKV was sent via `send_video`; missing thumbnails were not generated | auto-generate a poster thumbnail when absent, pass thumbnails to every video/document upload, send MKV as a document with its thumbnail |
| Subtitles | no MKV soft-subtitle muxing in the encoder | added `subtitle_input_args`, `mux_subtitles`, MKV-only subtitle inputs in `build_ffmpeg_cmd` / `encode_video`, wired job `extra["subtitles"]` |
| UI | result buttons lacked source badges / multi-site counts; `/sites` alias missing; `/sources` showed display names only | badges and “+N sites”, `/sites` alias, provider ids + tube hosts in `/sources`, tube header shows source count |
| Tests | `test_duration_fallback_parses_ffmpeg_stderr` assumed the host has no ffprobe and failed on hosts that do | test now simulates a missing ffprobe via `config.FFPROBE` |
| Tests | engine-order test asserted yt-dlp first | updated to assert yt-dlp last in every branch |
| Branding | original-author names / credit lines in comments, README and log filename | scrubbed code/UI/README references; default log file renamed to `AutoAnime.log`; `LICENSE` and `LICENSES/NOTICE` left intact |
| Docs | README described old provider/tube counts, old engine order and paid plans | rewrote README with current provider/tube tables, search/download/thumbnail/container features, rejected-site evidence and test results |

## Verification

- `python -m pytest -q` — 533 passed
- `ruff check .` — All checks passed
- `python scripts/selfcheck.py` — 91/91 passed
- `python scripts/healthcheck.py --tube` — 18/18 tube sources KEEP
- `python scripts/healthcheck.py --anime` — 6 registered providers healthy; arena catalogue 57/151 healthy on the full sweep
- `python -m compileall -q anime_sources tube_sources autoanime webapp` — clean

## Known limitations

- Arena catalogue includes sites whose upstream markup drifts; dead sites cool
  down automatically and the owner can disable them, but 151-site live health
  remains network-dependent.
- Several adult sites remain unregistered because their players are gated by
  `nhplayer.com` proof-of-work or client-side-only players (see README table).
- Real Telegram upload behavior (thumbnails on MKV documents, 2 GB splitting)
  is covered by unit tests and the mock client; live confirmation needs a bot
  token and channel.


## Pass 7 — next-level upgrade

| Area | Change |
|---|---|
| Arena catalogue | Full live sweep of all 146 site adapters (search → series → stream); 139 dead/blocked adapters moved to `DISABLED_KEYS`, 7 active healthy sites remain; `all_sites()` filters disabled keys while `SITES` keeps history |
| Anime providers | Added 11 adult-gated providers: 5 healthy arena adapters (`hstream2`, `h4free`, `hverse`, `hmamatv`, `hgasm2`) and 6 tube-backed providers (`hanime1`, `hentaiworld`, `hentaibros`, `hentaisea`, `hentaimoon`, `hentaimama`); 18 registered + arena, 7 active by default |
| Tube sources | Added 3 live sources: `hanimemoe` (hanime.moe → vimbed HLS), `hentaivideos` (hentaivideos.net → mp4), `hentaistream` (tube.hentaistream.com → frames iframe mp4); 21 total |
| Search speed | Circuit breaker (2 failures → 60s cooldown), adaptive per-provider timeouts based on last latency, `reset_breakers()`; tests added |
| Uploads | `scripts/upload_selftest.py` mock-client pipeline check; tests for >limit split path, MKV document, thumbnail attachment; documented live confirmation needs `TELEGRAM_BOT_TOKEN` |
| Branding | Removed remaining upstream attribution comments from `anime_sources/base.py`, `arena_sites.py`, `anime_search.py`; `LICENSE`/`LICENSES/NOTICE` untouched |
| Verification | pytest full suite green (see final run), ruff clean, selfcheck 91/91, tube healthcheck 21/21 |

### Remaining limitations

- 50+ adult tube sources could not be reached without bypassing gates: the
  broad 155-domain live probe found only 3 additional plain-HTTP sources;
  the rest are dead/parked, Cloudflare-403, nhplayer/dooplayer proof-of-work
  or JS-only players (evidence table in README).
- Anime providers are 18 registered (7 active without adult mode); most
  arena adapters fail live search/series/stream from this network, so only
  the 7 passing ones remain active.


## Pass 8 — full-catalogue search coverage

| Area | Change |
|---|---|
| Arena coverage | Separated "searchable" from "stream-healthy": full 146-site liveness probe found 29 truly dead/parked domains (moved to `DISABLED_KEYS`); the other 117 sites (71 SFW, +46 adult with `ANIME_ADULT_SOURCES` / `ANIME_ARENA_ADULT`) are now searched on every query. Previous 139-key prune wrongly excluded sites that only failed stream resolution |
| Search fan-out | `search_all` no longer skips health-cooldown sites; all searchable sites are attempted, down sites sorted last; concurrency raised to 96 lanes, 5 s per-site timeout, 8 s deadline, plus a per-provider budget in `search_anime` so a slow provider cannot stall the fan-out |
| Adult setting | Added `ANIME_ARENA_ADULT` config (defaults to `ANIME_ADULT_SOURCES`) and coverage counters (`searchable_site_count`, `arena_site_count`) exposed through `/api/health` and the web UI ("searching X of Y anime sites") |
| Tests | Added coverage test proving every searchable site is attempted even when marked down, and searchable-count tests for adult on/off |
| Live check | Full search (`one piece`) with adult enabled completes in ~14 s and returns arena + legacy provider hits; arena alone returns 60 rows in ~6 s |

### Remaining limitations

- Many of the 117 searchable arena adapters still return no results or fail
  stream resolution from this network (anti-bot/Cloudflare/upstream markup
  drift); they remain searchable and are tracked by health state, but only a
  subset produce playable streams.
- Live Telegram upload confirmation still requires a bot token; the mock
  pipeline check is `scripts/upload_selftest.py`.
