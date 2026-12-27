# COMMAND AUDIT — `arena/a1809a0b-auto-anime-bot`

Full command-to-handler-to-callback map, verified against the source at
HEAD. Permission model: **gate** = banned/allowlist/force-sub check
(`common.gate`), **admin** = `_require_admin` (owner or DB admin, checked
*inside* the handler), **owner** = `is_owner` check inside the handler.
Every command below is reachable through `_command_dispatcher`
(`handlers/__init__.py`); an unknown command falls back to the help card.

## User commands (permission: gate)

| Command | Aliases | Handler | Input | Buttons/state | Result |
|---|---|---|---|---|---|
| /start | — | `start.start_cmd` | optional `dl_<token>` deep link | home card + nav | home / file delivery |
| /help | — | `start.help_cmd` | — | home/channel | command table |
| /about | — | `start.about_cmd` | — | home | engine availability + about |
| /ping | — | `start.ping_cmd` | — | — | latency card |
| /anime | — | `anime.anime_cmd` | name arg or pending prompt | `hint:anime` | search results |
| /manga | — | `manga.manga_cmd` | name arg or pending prompt | `hint:manga` | manga results |
| /search | — | `manga.search_cmd` | name | — | manga results |
| /tube | — | `tube.tube_cmd` | title or URL | `hint:tube` | tube results |
| /video | — | `video.video_cmd` | page URL | — | vendor episodes |
| /dl | — | `manga.dl_cmd` | `<source> <url>` | — | direct chapter job |
| /sources | — | `manga.sources_cmd` | — | `sources` | manga source list |
| /format | — | `manga.format_cmd` | pdf/cbz | `fmt:*` | format preference |
| /styles | — | `posters.styles_cmd` | — | `pstyle:*` | poster style gallery (14 styles, computed from `dataset.POSTERS`) |
| /poster | — | `posters.poster_cmd` | name | `hint:poster` | poster render |
| /ongoing, /schedule | alias | `ongoing.ongoing_cmd` | — | `ongoing:*/schedule:*` | release schedule |
| /track, /untrack, /tracks | — | `ongoing.track_cmd` / `untrack_cmd` / `tracks_cmd` | title | — | tracker management |
| /favorites | /favs | `anime.favorites_cmd` | — | `favs:*`, `favopen:*` | favorites list |
| /cancel | — | `admin.cancel_cmd` | optional `<job_id>` | — | clears pending input, stops broadcast, cancels the caller's running/queued jobs (admin: any job by id) |
| /settings | — | `admin.settings_cmd` | — | `fmt:*` | user format settings |

## Channels / force-sub (permission: gate; channel adds require admin rights on the target chat)

| Command | Aliases | Handler | Callbacks | Notes |
|---|---|---|---|---|
| /setmap | — | `channels.setmap_cmd` | — | map anime → channel |
| /maplist | — | `channels.maplist_cmd` | — | mapping list |
| /unmap | — | `channels.unmap_cmd` | — | remove mapping |
| /makechannel | — | `channels.makechannel_cmd` | — | create + register channel |
| /fsub | — | `channels.fsub_cmd` | `fsub:check` | force-sub status |
| /fsubadd, /fsubdel, /fsubapprove | — | `channels.fsub*_cmd` | `fsub:*` | admin panel behind `cb_admin`→admin check |
| /addchnl | — | `channels.addchnl_cmd` | `pch:*` | poster channel |
| /mychnls | — | `channels.mychnls_cmd` | `pch:*` | list channels |
| /removechnl | — | `channels.removechnl_cmd` | `pch:*` | remove channel |
| /brand | — | `channels.brand_cmd` | pending `brand` | poster brand |

## Admin commands (permission: admin, validated inside the handler)

| Command | Aliases | Handler | Notes |
|---|---|---|---|
| /manage | — | `admin.manage_cmd` | admin panel (`adm:*` buttons) |
| /users | — | `admin.users_cmd` | user list |
| /stats | — | `admin.stats_cmd` | stats card |
| /broadcast | — | `admin.broadcast_cmd` | pending `broadcast`; stoppable via /cancel |
| /getlog | — | `admin.getlog_cmd` | log file delivery |
| /ban, /unban | — | `admin.ban_cmd` / `unban_cmd` | ban management |
| /autodel | — | `admin.autodel_cmd` | auto-delete setting |
| /restart | — | `admin.restart_cmd` | process restart |
| /engines | — | `admin.engines_cmd` | engine stats + live test (`adm:enginetest`) |
| /admins | — | `admin.admins_cmd` | read-only listing (gate only) |
| /addadmin, /rmadmin | /add_admin, /rm_admin | `admin.addadmin_cmd` / `rmadmin_cmd` | **owner-only inside** (`message.from_user.id != config.OWNER_ID` check) |

## Owner-only (permission: owner, validated inside the handler)

| Command | Aliases | Handler | Callbacks |
|---|---|---|---|
| /owner | /panel | `owner.owner_cmd` | `own:*` (panel, encmode, animesites, vendors, engines…) |
| /encmode | — | `owner.encmode_cmd` | `own:encmode` cycles the encoding policy |
| /vendors | — | `owner.vendors_cmd` | `own:vendors` |

## Callback routes (router: `handlers/callbacks.py`)

Explicit heads: `home, help, settings, sources, animesources, fsub:check,
noop, fmt:, hint:, get:, jcancel:`. Pattern heads (all require
`gate_callback`): `as:, ansrc:, ansrt:, ansra:, ansrx:, ap:, ae:, aq:,
adl:, ada:, ab:, favs:, favopen:, afav:, rfav:, arng:, arq:, arr:,
msearch:, mres:, mch:, mdl:, mrng:, tsearch:, tpick:, tb:, tq:, tqa:,
vpick:, vep:, vback:, ppick:, pstyle:, part:, ppng:, pch:, fsub:,
schedule:, ongoing:, adm:, own:`.

Audit findings (all verified fixed or correct):

1. **No dead buttons**: every literal `btn(...)` callback head used across
   `autoanime/ui` and `autoanime/handlers` has a router branch — enforced
   by `test_router_handles_every_button_head`.
2. **No orphan routes**: every `head ==` branch corresponds to buttons
   produced by `templates.py` builders (search pagination, episode lists,
   quality pickers, poster flows).
3. **Server-side permissions**: `adm:*` checks `is_admin` inside the
   handler; `own:*` checks `is_owner` inside; both verified by tests with
   a non-privileged user.
4. **Callback ownership**: `jcancel:{job_id}` (new) cancels only the
   caller's own job, or any job for admins; favorites always write to the
   presser's own user id; `get:` sends the stored file to the presser (by
   design for channel deep links).
5. **Expired state**: every cache-backed route answers "Expired. Search
   again." when the token is gone; caches are size-pruned (`state.prune`).
6. **Unknown payloads**: the router's final `else` answers with a polite
   "not active anymore" instead of hanging; exceptions answer with an
   alert and are reported via `report_error`.

## No-silent-death guarantee (post-audit, user-reported)

A user hit `/start` → **no reply**. Root cause: `home_card` formatted its
counts with `.format()` over a concatenated atom that included the
already-substituted f-string — any Telegram first name containing `{` or
`}` crashed the card (`KeyError`), the dispatcher swallowed the exception,
and the user got silence. Fixed: all segments are f-strings now (no
re-scan), and a 54-command smoke test (`tests/test_command_smoke.py`)
calls **every** registered handler and asserts it actually replies. The
command/text dispatchers now also send the user a visible "❌ Command
failed" card before reporting to the owner — a handler failure can never
be silent again.

## `/cancel` (audit issue)

`/cancel` previously cleared pending input and stopped broadcasts but did
**not** touch download jobs. It is now connected to the real job manager:

- `/cancel` — clears pending input, flags a running broadcast to stop,
  and cancels **all** of the caller's active + queued jobs; the card
  reports how many were cancelled (or "no active downloads" when none).
- `/cancel <job_id>` — cancels one specific job; non-admins may only
  target their own jobs (checked inside the handler).
- The progress card carries a **⏹ Cancel job** button (`jcancel:{id}`)
  with the same ownership rule enforced in the callback.
- Help text updated (`start.HELP_COMMANDS`); tests:
  `tests/test_command_audit.py` (14).
