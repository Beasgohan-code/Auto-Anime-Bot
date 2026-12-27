"""Owner-only control panel (``/Owner``).

Everything here is restricted to ``config.OWNER_ID`` — admins that are not
the owner cannot open it.  The panel is the single place where the owner
switches the encoding policy, inspects recent jobs and restarts the
service.  Premium (custom) emoji enable themselves automatically — no
emoji management commands exist.
"""

from __future__ import annotations

import logging
import os
import sys
import time

import config
from autoanime import db as db_module
from autoanime.handlers.common import upsert_user
from autoanime.services import encoding_policy, emoji as emoji_service
from autoanime.services.jobs import manager
from autoanime.ui import cards
from autoanime.ui.keys import btn, kb, DANGER, PRIMARY, SUCCESS
from autoanime.ui.send import answer_cb, edit_card, send_card
from autoanime.ui.templates import anime_owner_site_buttons
from autoanime.utils.formatting import escape

log = logging.getLogger("autoanime.owner")
db = db_module.db
SITE_PAGE = 12


def is_owner(user_id: int) -> bool:
    """True only for the bot owner (admins do not count)."""
    try:
        owner = int(config.OWNER_ID or 0)
    except (TypeError, ValueError):
        return False
    return bool(owner) and int(user_id) == owner


async def _deny(client, message) -> None:
    await send_card(client, message.chat.id, cards.simple_card(
        "🚫 Owner only", "This panel is restricted to the bot owner."))


async def _panel_card() -> str:
    """Build the owner overview card."""
    from autoanime.services.vendors import KIND_LABELS, vendor_counts, vendor_summary

    counts = vendor_counts(include_adult=True)
    uptime = max(0, int(time.time() - _started_at()))
    stats = manager.stats
    pairs = [
        ("🟢 Status", "running"),
        ("⏱️ Uptime", f"{uptime // 3600}h {uptime % 3600 // 60}m"),
        ("📦 Queue", str(manager.queue_size())),
        ("✅ Jobs done", str(stats.get("done", 0))),
        ("❌ Jobs failed", str(stats.get("failed", 0))),
        ("⏹️ Jobs cancelled", str(stats.get("cancelled", 0))),
        ("💾 Persist errors", str(stats.get("persist_errors", 0))),
        ("🧩 Encoding", escape(await encoding_policy.describe())),
        ("🎭 Premium emoji", escape(_emoji_status())),
        ("🧪 Vendors", escape(vendor_summary(include_adult=True))),
        ("🎞️ Sources", " · ".join(
            f"{KIND_LABELS.get(k, k)} {v}" for k, v in counts.items() if v)),
        ("🌐 Anime sites", escape(await _anime_site_summary())),
        ("📝 Log channel", str(config.SERVICE_LOG_CHANNEL or config.LOG_CHANNEL or "—")),
        ("🤖 Version", escape(config.VERSION)),
    ]
    recent = manager.recent_jobs(5)
    if recent:
        pairs.append(("🗂️ Recent jobs", escape(", ".join(
            f"{j.title[:18]} E{j.episode}" for j in recent))))
    return cards.settings_card("👑 Owner panel", pairs,
                                note="Only you can see this panel.")


def _emoji_status() -> str:
    """One-line premium-emoji status: auto catalogue + explicit overrides."""
    try:
        catalogue = emoji_service.catalogue_mapping()
        active = emoji_service.current_map()
        overrides = sum(1 for g, v in active.items() if catalogue.get(g) != v)
        return f"auto ({len(catalogue)} glyphs · {overrides} override(s))"
    except Exception:  # noqa: BLE001
        return "catalogue unavailable"


async def _anime_site_summary() -> str:
    """One-line arena-catalogue summary for the owner panel."""
    try:
        from anime_sources import arena_sites
        total = len(arena_sites.SITES)
        good, shaky, down = arena_sites.health_counts()
        return f"{total} total · {good} good · {shaky} shaky · {down} down"
    except Exception as exc:  # noqa: BLE001
        return f"unavailable ({exc})"


def _started_at() -> float:
    from autoanime.handlers.state import START_TIME
    return START_TIME


def _panel_buttons() -> list[list]:
    rows = []
    for job in manager.recent_jobs(4):
        if job.extra.get("encoded"):
            continue
        label = f"🧩 Encode {job.title[:16]} E{job.episode}"
        rows.append([btn(label, f"own:encode:{job.id}", style=SUCCESS, raw=True)])
    rows += [
        [btn("🧩 Encoding mode", "own:encmode", style=PRIMARY, raw=True),
         btn("🌐 Anime sites", "own:animesites", style=PRIMARY, raw=True)],
        [btn("📊 Stats", "adm:stats", style=PRIMARY, raw=True),
         btn("⚙️ Admin settings", "adm:adminsettings", style=PRIMARY, raw=True)],
        [btn("🎬 Engines", "adm:engines", style=PRIMARY, raw=True),
         btn("🧾 Log file", "adm:logs", style=PRIMARY, raw=True)],
        [btn("♻️ Restart", "own:restart", style=DANGER, raw=True),
         btn("🏠 Home", "home", style=DANGER, raw=True)],
    ]
    return rows


def _panel_kb():
    return kb(*_panel_buttons())


# --------------------------------------------------------------------- command
async def owner_cmd(client, message) -> None:
    """``/Owner`` — open the owner panel."""
    await upsert_user(message)
    if not is_owner(message.from_user.id):
        await _deny(client, message)
        return
    await send_card(client, message.chat.id, await _panel_card(), _panel_kb())


# -------------------------------------------------------------------- callbacks
async def cb_owner(client, callback, action: str, key: str = "") -> None:
    """Handle the owner-panel buttons."""
    if not is_owner(callback.from_user.id):
        await answer_cb(callback, "Owner only.", alert=True)
        return

    if action == "panel":
        await edit_card(client, callback.message.chat.id, callback.message.id,
                        await _panel_card(), _panel_kb())
        await answer_cb(callback)
        return

    if action == "encmode":
        mode = await encoding_policy.cycle_mode()
        await answer_cb(callback, f"Encoding mode: {mode}", alert=False)
        await edit_card(client, callback.message.chat.id, callback.message.id,
                        await _panel_card(), _panel_kb())
        return

    if action == "animesites":
        await _render_anime_sites(client, callback, 1)
        await answer_cb(callback)
        return

    if action == "animesitetoggle":
        page, _, site_key = key.partition(":")
        await _toggle_anime_site(client, callback, site_key, page)
        return

    if action == "encode":
        await _encode_recent(client, callback, key)
        return

    if action == "restart":
        await answer_cb(callback, "Restarting…", alert=False)
        await edit_card(client, callback.message.chat.id, callback.message.id,
                        cards.simple_card("♻️ Restarting", "The bot will be back in a few seconds."),
                        _panel_kb())
        await _restart(client)
        return

    await answer_cb(callback, "Unknown action.", alert=True)


async def _render_anime_sites(client, callback, page: int = 1) -> None:
    """Owner view of the vendored anime-site catalogue (enable / disable)."""
    from autoanime.services import anime_search

    rows = anime_search.arena_site_rows(include_adult=True)
    disabled = set(await anime_search.disabled_site_keys())
    enabled = {r["id"] for r in rows} - disabled
    html = cards.anime_sources_card(rows, enabled, page=page, per_page=SITE_PAGE,
                                    total=len(rows), selected_label="✅ Enabled",
                                    mark_on="✅", mark_off="🚫",
                                    stats_line=anime_search.search_stats_line())
    buttons = anime_owner_site_buttons(rows, disabled, page=page, per_page=SITE_PAGE)
    await edit_card(client, callback.message.chat.id, callback.message.id, html, buttons)


async def _toggle_anime_site(client, callback, site_key: str, page: str = "1") -> None:
    """Switch one arena site on / off for every user."""
    from autoanime.services import anime_search

    if not site_key:
        await answer_cb(callback, "Unknown site.", alert=True)
        return
    disabled = set(await anime_search.disabled_site_keys())
    if site_key in disabled:
        disabled.discard(site_key)
        note = f"✅ {site_key} enabled"
    else:
        disabled.add(site_key)
        note = f"🚫 {site_key} disabled"
    await anime_search.set_disabled_site_keys(sorted(disabled))
    try:
        number = int(page)
    except (TypeError, ValueError):
        number = 1
    await _render_anime_sites(client, callback, number)
    await answer_cb(callback, note)


async def _encode_recent(client, callback, job_id: str) -> None:
    """Re-run a recent job with encoding switched on."""
    job = manager.recent.get(job_id)
    if job is None:
        await answer_cb(callback, "That job is no longer available.", alert=True)
        return
    import copy

    new_job = copy.copy(job)
    new_job.id = os.urandom(2).hex()
    new_job.encode = True
    new_job.extra = dict(job.extra)
    new_job.extra["encode_requested"] = True
    new_job.extra["requested_by"] = callback.from_user.id
    await manager.enqueue(new_job)
    await answer_cb(callback, "Encoding queued.", alert=False)
    await edit_card(client, callback.message.chat.id, callback.message.id,
                    await _panel_card(), _panel_kb())


async def _restart(client=None) -> None:
    """Restart the process (owner only)."""
    import asyncio

    from autoanime.services.service_log import notify_restart
    try:
        await notify_restart(client, "Restart requested from the owner panel.")
    except Exception:  # noqa: BLE001
        pass
    try:
        await asyncio.sleep(1.0)
        os.execv(sys.executable, [sys.executable] + sys.argv)
    except Exception as exc:  # noqa: BLE001
        log.error("restart failed: %s", exc)
        sys.exit(1)


# -+ commands

async def encmode_cmd(client, message) -> None:
    """``/encmode [all|owner|off]`` — show or change the encoding policy."""
    await upsert_user(message)
    if not is_owner(message.from_user.id):
        await _deny(client, message)
        return
    parts = (message.text or "").split(None, 1)
    arg = parts[1].strip().lower() if len(parts) > 1 else ""
    if arg:
        if arg not in encoding_policy.MODES:
            await send_card(client, message.chat.id, cards.simple_card(
                "❌ Unknown mode", "Use <code>all</code>, <code>owner</code> or <code>off</code>."))
            return
        await encoding_policy.set_mode(arg)
    mode = await encoding_policy.get_mode()
    await send_card(client, message.chat.id, cards.simple_card(
        "🧩 Encoding", escape(await encoding_policy.describe()) +
        f"<br/><code>{escape(mode)}</code>"))


async def vendors_cmd(client, message) -> None:
    """``/vendors`` — every registered content source, grouped by family."""
    await upsert_user(message)
    if not is_owner(message.from_user.id):
        await _deny(client, message)
        return
    from autoanime.services.vendors import KIND_LABELS, vendor_rows

    rows = vendor_rows(include_adult=True)
    grouped: dict[str, list[str]] = {}
    for row in rows:
        grouped.setdefault(row["kind"], []).append(
            f"{row['name']}" + (" 🔞" if row.get("note") == "adult" else ""))
    body = "<p>" + escape(" · ".join(
        f"{KIND_LABELS.get(k, k)} {len(v)}" for k, v in sorted(grouped.items()))) + "</p>"
    # keep the card inside Telegram's 4096-character limit
    budget = 3600 - len(body)
    skipped = 0
    for kind, names in sorted(grouped.items()):
        if budget < 120:
            skipped += len(names)
            continue
        head = f"<p><b>{escape(KIND_LABELS.get(kind, kind))}</b> ({len(names)})<br/>"
        room = budget - len(head) - 8
        shown, used = [], 0
        for name in names:
            cost = len(name) + 2
            if used + cost > room:
                break
            shown.append(name)
            used += cost
        hidden = len(names) - len(shown)
        text = ", ".join(shown)
        if hidden > 0:
            text += f" … +{hidden} more"
            skipped += hidden
        chunk = head + escape(text) + "</p>"
        body += chunk
        budget -= len(chunk)
    if skipped:
        body += f"<p><i>… {skipped} more source(s) — open the owner panel for the full list</i></p>"
    await send_card(client, message.chat.id,
                    cards.simple_card("🧪 Vendors", body))


__all__ = [
    "cb_owner", "encmode_cmd", "is_owner", "owner_cmd",
    "vendors_cmd",
]
