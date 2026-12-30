# UI AUDIT — cards, shared layer, fallback behavior

Verified against the source at HEAD. Improve-only policy: existing visuals
were kept; nothing was removed.

## Shared component layer

- All cards are built in `autoanime/ui/cards.py` on one shell
  (`rich_heading` h2 + body + optional `rich_hr`/`rich_footer`), rendered
  by richgram as native rich messages with the classic-HTML fallback in
  `send_card`/`edit_card` (rich → classic HTML → never raises).
- Progress/success/failure/queued/cancelled cards for every job type share
  `progress_card`, `done_card`, `error_card`, `simple_card`.
- New shared components (Phase 5): `error_card(title, message, hint)` —
  consistent ❌ card with a next-step hint; `empty_state_card(title, what,
  hint)`; `status_line(ok, text)` 🟢/🔴.
- Inline job cards (failed / cancelled / session warning / uploaded log /
  chapter sent / tracker announcement) were moved onto the shared builders.

## Registry-truthful claims

- `home_card`: site count (`arena_site_count()`), quality count
  (`len(QUALITIES)`) and poster-style count (`len(dataset.POSTERS)`) are
  computed at render time — no hard-coded catalogue numbers anywhere in
  the card (regression-tested: the literal "146 sites" must not return).
- Search cards show the actual source/site counts that were searched.
- `/styles` poster gallery and `/vendors` counts come from the live
  registries.

## Card inventory (all audited)

| Card | Builder | Notes |
|---|---|---|
| Home | `home_card` | registry counts, expandable intro, "What can I do?" details |
| Help | `help_card` | command table (`HELP_COMMANDS`), /cancel updated |
| About | `start.about_cmd` | real engine availability |
| Search results | `search_header` | zero-result empty state with guidance |
| Episodes / series | `episode_header`, `series_header` | expandable synopsis |
| Quality picker | `quality_header` | per-profile notes |
| Favorites | `favorites_card` | empty state + paging |
| Manga search/chapters | `manga_search_header`, `manga_chapters_header` | source + counts |
| Poster gallery | `posters.styles_cmd` | poster preview per style |
| Schedule / tracker | `schedule_card`, `tracker_card` | empty states |
| Settings | `settings_card` | key-value pairs |
| Force-sub | `fsub_card`, `fsub_admin_card` | join instructions + admin status |
| Admin / owner panels | `admin.manage_cmd`, `owner._panel_card` | server-side permission checks |
| Queue/progress | `progress_card` (+ job id, elapsed/ETA, warnings, ⏹ cancel button) | one model for all job types |
| Done | `done_card` | per-file rows, failed qualities marked |
| Failure | `error_card` (job failed) | reason + next-step hint |
| Cancelled | `simple_card("⏹️ Job cancelled")` | states other jobs were not affected |

## Escaping & robustness

- Untrusted strings (titles, queries, error text, user names) pass through
  `escape()` before rich markup; covered by tests (`<script>` payloads,
  user names, error messages).
- LivePanel (Phase 2): FloodWait wait-and-retry (≤30 s), dead-panel
  recreation (≤2 recreates), failed-edit content retried on the next
  update, final transition always force-delivered, cancellation untouched.
- Premium custom emoji auto-enable at startup with standard-emoji
  fallback (`emoji_catalogue` + `send._premium`); the catalogue gate test
  fails the suite if any new glyph is unmapped.
- Classic-HTML fallback verified by `edit_card` returning False only after
  both rich and classic attempts fail (tests).

## Live search board (reference UI-style, better)

The thinking card during anime/manhua searches no longer rotates generic
status lines only — it renders a **real per-source progress board**:
every source starts ⏳ and flips to `✅ <name> — N hits` or
`❌ <name> — no results` **as it answers** (capped at 8 rows + a
"+N more sources" line for mobile). The `<tg-thinking>` tag, rotating
phase and classic fallback are unchanged; a broken board callback can
never break the search itself.

The results card now lists the **top-3 medal matches inline** (title +
type) alongside the counts, so the best hits are visible in the card
text, not only in the buttons; page-1 pagination keeps the top block.

Wiring: `search_anime(..., progress_cb=)` and
`search_manga(..., progress_cb=)` fire exactly once per provider with the
raw hit count; `run_processing(..., live_rows_fn=)` streams the board
into every thinking frame. Tests: `tests/test_search_ui_live.py` (9).

## Known visual debts (accepted, improve-only scope)

- Button labels/panel layouts kept as-is by policy; further redesign is
  out of scope for this audit round.
- Failure cards do not yet carry a retry *button* (a new callback route +
  job re-enqueue flow); retry today = re-search or `/cancel`-then-restart.

## UX polish round

- Honest no-results cards: `no_results_card(query, answered, total)` —
  when fewer than 60% of sources answered, the card says so ("many were
  slow or unreachable — try again") instead of blaming the query;
  anime + manhua flows use it (they know the live board).
- Result-card medals render as a richgram table (🥇🥈🥉 / Title / Source)
  matching the live-board look.
- `system_strip()` extracted and shared; `/stats` (command + admin
  button) now shows the live ◈ SYSTEM CPU/RAM strip via
  `keepalive._runtime_resources()`.

## reference UI-style search status (no processing card)

Owner direction: search must look like reference UI — no ⚙ Processing
chrome. All three search flows (anime, manhua, tube) now stream
`search_frame` via `run_search`: a plain
`⋯ Searching ALL sources for: <query>…` blockquote that fills in with
the "N of M sites answered" line and the live grouped table, then is
replaced by the results card. No heading, no spinner phases, no
tg-thinking tag, no footer. `run_processing` (thinking card) remains
for non-search uses; both share the `_run_live` streaming loop.

## Grouped live results table (thinking card)

Owner corrections applied (round 2): the board renders richgram's
original `<table>` markup (never a `<pre>` monospace box), frame 1
already shows the "N of M sites have answered" line with a waiting note
(no dead frame while the fan-out runs), the Sites column shows the real
site labels from the row `site_key` (arena adapters' raw `source` field
is content-type junk like "TV"), the `·18` badge only fires for
genuinely adult catalogue sites (`adult_site_keys()` filters
`s.adult` directly — `all_sites(adult=True)` means "include", not
"only"), and repeated site names within one title are deduped.

The per-source ⏳/✅ board was replaced (owner direction) by a grouped
`# / Title / Sites` table that assembles as sources answer:
`LiveBoard` (thinking.py) groups raw rows by normalised title, ranks
best-match first (match score, then site count), caps at 8 rows, shows
up to 3 site names + `+N` extras per title and a `·18` badge for adult
catalogue hits. Rendered with the display-width-aware monospace table
from `autoanime/ui/tgui.py` (extracted from reference UI, GPL-3.0 —
emoji/CJK safe). An "N of M sites have answered" progress line sits
above the table. `progress_cb(pid, count, rows)` now carries the rows.

## Search-stats line on the owner sites card

`anime_sources_card(..., stats_line=)` appends one escaped note line
("🔎 N searches · ⚡ N cached · ⚠️ N failed") built from
`anime_search.search_stats_line()`; the owner panel passes it on every
render. Empty when nothing has run yet — no noise by default.

## LIVE ENCODE ENGINE panel

The encode/upload phase now renders the owner's mock as a real card:
braille spinner, release title, "▸ Task #N • Elapsed • Done N/M",
overall `█▒░` bar + `Parallel N×Enc • ⚡N×Up`, a per-quality richgram
table (◐ running rows with real KB/s from growing output files, ffmpeg
speedup, bytes, ETA; ✅ done rows with sizes; ✕ failed rows with
errors) and a ◈ SYSTEM strip (CPU/RAM bars, 🔥 PEAK ●●● at ≥85% CPU,
graceful "n/a" without psutil). Encodes now run up to
`ENCODE_CONCURRENCY` (default 2) in parallel — per-quality failure
isolation and profile-order results preserved; uploads render in the
same engine card (Uploaded/Up/waiting rows) while keeping the durable
intent → verified-upload sequence unchanged. New glyphs
(█▒░▸◈◐◌●○✕ + braille spinner frames) added to the emoji EXCLUDED set.
Uploads now ALSO run up to `UPLOAD_CONCURRENCY` (default 2) in parallel
(`⚡N×Up` is real): durable intent rows are still written before any
upload starts, the session→bot fallback is per file, failures stay
isolated, results assemble in profile order, and the OG-upload feature
plus the every-upload-failed guard are preserved.
