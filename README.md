# Auto Anime Bot

A Telegram bot and web control panel that searches anime, manga and adult
tube sites across many live sources, downloads through a multi-engine layer
with automatic fallback, encodes every episode in five qualities (MP4 and
MKV), and uploads with thumbnails to Telegram channels or private chats.

> **Architecture at a glance**
>
> - `anime_sources/` — in-process anime providers + a 146-site catalogue (`arena`)
> - `tube_sources/` — 21 live adult tube site scrapers + generic extractor
> - `sources/` — 131 manga/manhua scrapers (PDF / CBZ builder)
> - `autoanime/` — Telegram handlers, UI cards, search, jobs, encoder, uploader
> - `webapp/` — FastAPI dark web UI (`/`, `/search`, `/dashboard`, `/api/*`)
> - `scripts/` — `healthcheck.py`, `selfcheck.py`, `e2e_test.py`

---

## Features

### Anime search

- **18 registered providers** (7 active by default, 11 adult-gated behind
  `ANIME_ADULT_SOURCES`): Hianime, Anikoto, AnimeSalt, AnimeGG, AniWave,
  AnimeHeaven, HStream, Hentai4Free, HentaiVerse, HentaiMama TV, HentaiGasm 2,
  Hanime1, HentaiWorld, HentaiBros, HentaiSea, HentaiMoon, HentaiMama and the
  **Arena catalogue**.
- **Fan-out search**: every registered provider and the whole arena catalogue
  are queried in parallel with per-source timeouts. Failures are isolated, so
  one slow or dead site never breaks the search.
- **Cross-source grouping**: the same show found on several sites keeps every
  playable hit, with a source list / count attached for badges (“also on N
  sites”) and relevance ranking (exact title first).
- **Source filter**: search one provider, a comma-separated list of provider
  ids, or `all`.
- **Caching**: shared TTL cache for search results and resolved streams;
  failed searches are never cached. Per-provider hit/time statistics are
  exposed to the UI and `/stats`.
- **Circuit breaker + adaptive timeouts**: a provider that fails twice in a
  row is skipped for a 60-second cooldown; per-provider timeouts shrink for
  fast sources and grow for slow ones. `reset_breakers()` clears state.
- **Site picker**: users choose which arena sites to search (🌐 Anime Sites);
  `/sources` (alias `/sites`) lists anime providers, arena site count, tube
  sources and manga sources.
- Episode lists, dub fallback, cross-source recovery, subtitle embedding,
  AniSkip OP/ED chapters, favourites and batch ranges (`1-12`, `all`).

### Live anime providers (verified: search → episodes → resolve)

| Provider id | Host | Notes |
|---|---|---|
| `hianime` | hianime.at / mirror fleet | Cloudflare-safe TLS fingerprint, walks mirrors |
| `anikoto` | anikototv.to | MegaPlay resolver |
| `animesalt` | animesalt.to | MegaPlay resolver |
| `animegg` | animegg.org | direct stream extraction |
| `aniwave` | animewave family | shared AniWave codebase |
| `animeheaven` | animeheaven.me | dedicated provider on the arena adapter |
| `arena` | 146-site catalogue (117 searchable, 29 dead disabled) | one provider, per-site health |
| `hstream2`, `h4free`, `hverse`, `hmamatv`, `hgasm2` | arena adult sites | dedicated arena adapters, adult-gated |
| `hanime1`, `hentaiworld`, `hentaibros`, `hentaisea`, `hentaimoon`, `hentaimama` | tube hosts | tube-backed providers, adult-gated |

Other in-process providers on disk (AllAnime, AniWorld, AnimeWorld India,
Zangetsu, GogoAnime, TokyoInsider, AnimePahe) stay disabled: live probes found
dead domains, Cloudflare walls, 0 results, or no playable streams (AllAnime
requires a signed `aaReq` token). Optional self-hosted Consumet / Aniwatch-API
adapters are enabled with `ANIMEDL_CONSUMET_URL` / `ANIMEDL_ANIWATCH_URL`.

### Tube sources (21 live sites)

Every tube source resolves through plain HTTP / HTML / JSON parsing — no
proof-of-work or anti-bot bypass is used.

| Source id | Host | Stream |
|---|---|---|
| `hentaicity` | hentaicity.com | HLS master + mobile.mp4 fallback |
| `hentaiocean` | hentaiocean.com | direct mp4 via `jsondata.mirrors` |
| `hentaicheeks` | hentaicheeks.com | HentaiOcean embed |
| `hentaihavenli` | hentaihaven.li | HentaiOcean embed |
| `hentaish` | hentai.sh | HLS master |
| `henvids` | henvids.com | HLS playlist |
| `hentaicab` | hentaicab.com | HLS |
| `hentaigasm` | hentaigasm.com | direct mp4 |
| `hmvmania` | hmvmania.com | direct mp4 |
| `myhentaimovie` | myhentaimovie.com | direct mp4 |
| `onlyhentaistuff` | onlyhentaistuff.com | direct mp4 (highest quality) |
| `hentaiplay` | hentaiplay.net | direct mp4 |
| `hanime1` | hanime1.me | signed mp4 (480p–2160p, highest picked) |
| `hentaiworld` | hentaiworld.tv | HLS master / direct mp4 |
| `hentaibros` | hentaibros.net | direct mp4 |
| `hentaisea` | hentaisea.com | direct `/stream/<id>.mp4` |
| `hentaimoon` | hentai-moon.com | direct `get_file` mp4 (1080p preferred) |
| `hentaimama` | hentaimama.io | admin-ajax player → embed mp4 |
| `hanimemoe` | hanime.moe | vimbed embed → HLS master |
| `hentaivideos` | hentaivideos.net | direct mp4 (`cdn3.streamhentai.org`) |
| `hentaistream` | tube.hentaistream.com | `/frames/` iframe → direct mp4 |

Any URL without a site scraper falls back to the generic extractor
(`/tube <url>`), which also handles direct mp4/m3u8 links.

#### Probed and rejected (live evidence)

| Site | Result | Reason |
|---|---|---|
| hentai.tv, hentaifox.tv, animeidhentai.com, uncensoredhentai.xxx, hentaihaven.co, hentaistream.xxx | rejected | player is `nhplayer.com` (proof-of-work + browser fingerprint) |
| hentaihaven.xxx, hentaihaven.com, hentaihaven.red, hentaihd.net, hentaiking.com | rejected | custom/Next.js player, no direct stream or auth-less API; embed returns 403 |
| watchhentai.net | rejected | dooplayer nonce-protected `admin-ajax` API |
| hstream.moe | rejected | Livewire JS player, no direct stream in HTML/API |
| oppai.stream | rejected | canvas/JS player, no extractable stream URL |
| haho.moe, nhentai.net, hanime.tv, miruro.tv, animeunity.tv | rejected | HTTP 403 / Cloudflare challenge from this network |
| muchohentai.com, zhentube.com, hentaifreak.org, hentai4free.net | rejected | search/player rendered client-side; no direct stream in page HTML |
| hentaidude.com, hentaigirl.com, hentai-moon.net, hentaipron.com/li, hentaisteam.com/net, hentai-chan.net, hentai-videos.net, hentai-stream.net, hentai-land.com, hentai-mama.com, hentai4you.org, hentai-yaoi.com, hentaihd.com variants | rejected | DNS-dead, parked, or expired domain |
| freehentai.org, hentaishare.com | rejected | 72-byte / 481-byte parked pages |
| hentai-chan, hentai2play, hentaims, hanime.moe (no catalog), haho.moe | rejected | no live catalog / gated |
| hentaifox.com, hentai2read.com | manga only | image galleries, handled by the manga engine, not video tubes |

### Manga / manhua

- **131 registered sources** (general + adult) through one registry and a
  compat layer; adult sources are hidden unless `MANGA_ADULT_SOURCES=true`.
- Search → chapters → pages → **PDF or CBZ** (`/format pdf|cbz`), with live
  page progress and disk-spooled streaming page writes (low RAM).
- Parallel search with per-source timeouts and direct `/dl <source> <url|slug>`.

### Download engines

Every job goes through one engine layer with fallback order and per-engine
win/fail statistics (`/engines` admin card).

| Engine | Used for | Notes |
|---|---|---|
| `aria2_rpc` / `aria2_cli` | direct media | split connections, resume |
| `curl_cffi` | direct media | Chrome TLS impersonation, one retry |
| `http` | direct media | Range resume from `.part`, one retry |
| `wget2` / `axel` | direct media | multi-connection, resume |
| `you_get` | pages / generic | extractor for hosts yt-dlp misses |
| `ffmpeg_hls` | HLS | stream copy with time progress |
| `nm3u8dlre` | HLS | encrypted / DASH streams |
| `ytdlp` | pages and universal fallback | **always LAST in every order branch** |

- HLS → `ffmpeg_hls` first; direct media → `aria2` first; page URLs →
  extractors first; yt-dlp is appended as the final fallback everywhere.
- Stream headers (`Referer`, `User-Agent`) travel with the stream to every
  engine (FFmpeg `-headers`, aria2/axel/wget2 `--header`, curl/httpx/yt-dlp
  `http_headers`).
- `DOWNLOAD_ENGINES` overrides the order; the yt-dlp-last invariant is kept.
- Failures report the per-engine error summary; progress events include the
  winning engine.

### Uploads: thumbnails, MP4 and MKV

- **Every video upload carries a thumbnail.** Jobs generate a 1280×720 poster
  thumbnail with FFmpeg + Pillow (title, season/episode, quality badge). When
  no thumbnail is supplied (Original upload, other paths), `upload_media`
  auto-generates one from the video (with a bare ffmpeg poster-frame
  fallback).
- **Containers**:
  - MP4 — H.264/AAC, `-movflags +faststart`, streamed as Telegram video.
  - MKV — HEVC/x265, uploaded as a **document** with the thumbnail attached
    (Telegram video uploads accept MP4 only).
- **Soft subtitles into MKV**: `mux_subtitles()` remuxes with `-c:v copy
  -c:a copy -c:s srt`; `build_ffmpeg_cmd(..., subtitles=[...])` adds subtitle
  inputs only for MKV profiles (MP4 ignores them).
- Quality profiles: `480p`, `720p`, `1080p`, `1080p HEVC` (MKV), `4K`.
- Files larger than `MAX_UPLOAD_MB` are split with stream copy and uploaded
  as parts. The file store and deep links (`t.me/<bot>?start=dl_<token>`)
  deliver stored qualities in private chat.

### Upload self-test

Live Telegram confirmation requires a bot token (`TELEGRAM_BOT_TOKEN` /
`BOT_TOKEN`) and a target chat. Without them, run the offline pipeline check:

```bash
python3 scripts/upload_selftest.py
```

It drives `upload_media` against a mock client and verifies MP4-as-video,
MKV-as-document, thumbnail attachment, auto-generated thumbnails and the
oversize split path.

### Telegram UI

- Rich cards via richgram with classic-HTML fallback; styled buttons via
  wzgram; premium custom emoji with standard-emoji fallback.
- Live search board showing per-source progress (hits / no results / in
  flight), top-match medals, grouped result titles.
- Result buttons show source badges and “+N sites” for cross-source matches;
  pagination uses ±100 jumps; every `callback_data` is ≤ 64 bytes.
- Honest no-results states, source picker, tube cards with source badges and
  quality picker, live download/encode/upload panels, `/stats`, `/sources`
  (alias `/sites`), favourites, ranges, force-sub, channels, posters, tracker.

### Web app

```bash
uvicorn webapp.main:app --host 0.0.0.0 --port 8080
```

- Dark responsive UI: landing page with dynamic source chips, search page
  with source filter + chips + badges, dashboard with engine availability,
  dynamic counts and live log stream.
- `/api/health` reports dynamic counts (anime providers, arena sites, manga,
  tube sources); `/api/sources` lists every source; `/api/search/anime`
  (awaited, source filter supported) and `/api/search/manga` return JSON.

### Configuration (common)

| Variable | Default | Purpose |
|---|---|---|
| `BOT_TOKEN` | — | Telegram bot token |
| `API_ID` / `API_HASH` | — | Telegram API credentials |
| `MAIN_CHANNEL` / `BACKUP_CHANNEL` / `LOG_CHANNEL` | — | Upload targets |
| `ANIME_ADULT_SOURCES` | `0` | Include adult anime + arena sites in search |
| `ANIME_ARENA_ADULT` | `ANIME_ADULT_SOURCES` | Explicitly include adult arena sites in search |
| `ANIME_SEARCH_DEADLINE` | `8` | Whole-catalogue fan-out deadline (seconds) |
| `MANGA_ADULT_SOURCES` | `0` | Include adult manga sources |
| `TUBE_ENABLED` | `1` | Enable the tube path |
| `QUALITIES` | `480p,720p,1080p,1080p HEVC,4K` | Encode profiles |
| `ANIME_SEARCH_TIMEOUT` / `ANIME_SEARCH_DEADLINE` | — | Per-source and catalogue timeouts |
| `DOWNLOAD_ENGINES` | — | Override engine order (yt-dlp still last) |
| `MAX_UPLOAD_MB` | — | Split threshold for uploads |

See `config.py` for the full list.

---

## Testing and health checks

```bash
python -m pytest -q                 # offline unit/integration suite
ruff check .                        # lint
python scripts/selfcheck.py         # offline self-check (91 checks)
python scripts/healthcheck.py --anime   # live anime providers + arena catalogue
python scripts/healthcheck.py --tube    # live tube sources (search → resolve → sample)
python scripts/healthcheck.py           # live manga sources
```

Latest results in this environment:

| Check | Result |
|---|---|
| `python -m pytest -q` | 533 passed |
| `ruff check .` | All checks passed |
| `scripts/selfcheck.py` | 91/91 passed |
| `scripts/healthcheck.py --tube` | 21/21 tube sources healthy |
| `scripts/upload_selftest.py` | 4/4 mock upload checks pass (MP4 video, MKV document, auto thumbnail, split parts) |
| `scripts/healthcheck.py --anime` | 6 default providers healthy; arena: 29 dead domains disabled, 117 sites searched (71 SFW / 117 adult-enabled) |

### Audit

See [AUDIT_REPORT.md](AUDIT_REPORT.md) for findings and fixes from the latest
pass (webapp async bugs, hardcoded counts, remote provider import, stale
test assumption, engine ordering, branding cleanup).

---

## License and notices

This project is distributed under the GPL-3.0 license in `LICENSE`.
Third-party notices and licenses are preserved in
[LICENSES/NOTICE](LICENSES/NOTICE).
