"""Upstream video-vendor handlers: search → series → episode → yt-dlp job.

The vendors come from ``sources/video/`` (vendored from
an upstream reference — see ``LICENSES/NOTICE``).  Download and the 5-quality encode pipeline
are the ones the anime side already uses.
"""

from __future__ import annotations

import asyncio
import time

import config
from autoanime.handlers.common import gate, gate_callback
from autoanime.handlers.state import new_token, prune
from autoanime.services import video as video_service
from autoanime.services.encoder import active_qualities, get_profile
from autoanime.services.jobs import Job, manager
from autoanime.ui import cards
from autoanime.ui.keys import btn, kb, PRIMARY, SUCCESS, DANGER
from autoanime.ui.send import LivePanel, answer_cb, edit_card, send_card
from autoanime.utils.formatting import escape

VIDEO_CACHE: dict[str, dict] = {}


# ---------------------------------------------------------------------------
# search
# ---------------------------------------------------------------------------
async def search_and_show(client, message, query: str) -> None:
    if not await gate(client, message):
        return
    query = (query or "").strip()
    sources = video_service.list_video_sources()
    if not query:
        await send_card(
            client, message.chat.id,
            cards.simple_card(
                "🎞️ Video search",
                f"Send a title or use <code>/video Sakura</code>.<br/>"
                f"<b>{len(sources)}</b> video vendors are loaded."),
            kb([btn("🏠 Home", "home", style=PRIMARY)]), reply_to=message.id,
        )
        return

    panel = LivePanel(
        client, message.chat.id,
        cards.simple_card("🎞️ Searching video vendors",
                          f"Searching <b>{len(sources)}</b> vendors for <b>{escape(query)}</b>…"),
    )
    await panel.start()
    results = await video_service.search_video(query)
    if not results:
        await panel.finish(
            cards.simple_card("❌ No results",
                              f"Nothing found for <b>{escape(query)}</b>.<br/>Try a shorter name."),
            kb([btn("🏠 Home", "home", style=PRIMARY)]),
        )
        return
    token = new_token()
    VIDEO_CACHE[token] = {"query": query, "results": results[:40], "ts": time.time(),
                          "selected": None, "series": None}
    prune(VIDEO_CACHE)
    await panel.finish(
        cards.simple_card("🎞️ Video results",
                          f"<b>{escape(query)}</b><br/>{len(results[:40])} result(s)"),
        _result_buttons(token, results[:40]),
    )


async def video_cmd(client, message) -> None:
    parts = (message.text or "").split(None, 1)
    await search_and_show(client, message, parts[1] if len(parts) > 1 else "")


def _result_buttons(token: str, results: list[dict]) -> list[list]:
    rows = []
    current = []
    for i, r in enumerate(results):
        label = f"🎞️ {r['title'][:28]}"
        current.append(btn(label, f"vpick:{token}:{i}", style=PRIMARY, raw=True))
        if len(current) == 2:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    rows.append([btn("🏠 Home", "home", style=DANGER, raw=True)])
    return rows


# ---------------------------------------------------------------------------
# callbacks
# ---------------------------------------------------------------------------
async def cb_pick(client, cb, token: str, idx: str) -> None:
    entry = VIDEO_CACHE.get(token)
    if not entry:
        await answer_cb(cb, "This search expired. Send the name again.", alert=True)
        return
    i = int(idx)
    results = entry["results"]
    if not (0 <= i < len(results)):
        await answer_cb(cb, "Invalid result.", alert=True)
        return
    r = results[i]
    entry["selected"] = {"idx": i, "result": r}

    await edit_card(client, cb.message.chat.id, cb.message.id,
                    cards.simple_card("🎞️ Loading series",
                                      f"<b>{escape(r['title'])}</b><br/>"
                                      f"Source: {escape(r.get('source_name') or r['source'])}"),
                    kb([btn("⏳ Loading…", "noop", style=PRIMARY, raw=True)]))
    await answer_cb(cb)

    series = await video_service.resolve_series(r["source"], r["id"])
    if not series or not series.get("episodes"):
        await edit_card(client, cb.message.chat.id, cb.message.id,
                        cards.simple_card("❌ No episodes",
                                          f"No episodes found for <b>{escape(r['title'])}</b>."),
                        kb([btn("🏠 Home", "home", style=DANGER, raw=True)]))
        return
    entry["series"] = series
    await edit_card(client, cb.message.chat.id, cb.message.id,
                    cards.simple_card("🎞️ Episodes",
                                      f"<b>{escape(series['title'])}</b><br/>"
                                      f"{len(series['episodes'])} episode(s)"),
                    _episode_buttons(token, series["episodes"]))


def _episode_buttons(token: str, episodes: list[dict]) -> list[list]:
    rows = []
    current = []
    for i, ep in enumerate(episodes[:20]):
        label = f"▶️ {ep['title'][:26]}"
        current.append(btn(label, f"vep:{token}:{i}", style=SUCCESS, raw=True))
        if len(current) == 2:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    rows.append([btn("⬅️ Back", f"vback:{token}", style=PRIMARY, raw=True),
                 btn("🏠 Home", "home", style=DANGER, raw=True)])
    return rows


async def cb_episode(client, cb, token: str, idx: str) -> None:
    entry = VIDEO_CACHE.get(token)
    if not entry or not entry.get("series"):
        await answer_cb(cb, "Expired. Search again.", alert=True)
        return
    episodes = entry["series"]["episodes"]
    i = int(idx)
    if not (0 <= i < len(episodes)):
        await answer_cb(cb, "Invalid episode.", alert=True)
        return
    ep = episodes[i]
    series = entry["series"]
    result = entry["selected"]["result"]

    user_id = cb.from_user.id
    chat_id = cb.message.chat.id
    deliver = chat_id if chat_id == user_id else user_id
    qualities = [p.key for p in active_qualities()]

    job = Job(
        kind="video",
        user_id=user_id,
        chat_id=deliver,
        title=series.get("title") or result.get("title") or "Video",
        season="1",
        episode=ep.get("num") or str(i + 1),
        url=ep["url"],
        source=result.get("source") or "",
        qualities=qualities,
        synopsis="",
        genres=[],
        score=None,
        year=None,
        audio="Japanese",
        announce=True,
    )
    job.extra["video_title"] = ep.get("title") or ""
    await manager.enqueue(job)
    await answer_cb(cb, f"✅ Queued: {len(qualities)} quality job(s)")
    if deliver != chat_id:
        await send_card(
            client, deliver,
            cards.simple_card("✅ Video job queued",
                              f"<b>{escape(job.title)}</b> — {escape(ep.get('title') or '')}<br/>"
                              f"Qualities: {', '.join(escape(q) for q in qualities)}<br/>"
                              "Live progress will show here."),
        )


async def cb_back(client, cb, token: str) -> None:
    entry = VIDEO_CACHE.get(token)
    if not entry:
        await answer_cb(cb, "Expired. Search again.", alert=True)
        return
    await edit_card(client, cb.message.chat.id, cb.message.id,
                    cards.simple_card("🎞️ Video results",
                                      f"<b>{escape(entry['query'])}</b><br/>"
                                      f"{len(entry['results'])} result(s)"),
                    _result_buttons(token, entry["results"]))
    await answer_cb(cb)


__all__ = [
    "VIDEO_CACHE", "cb_back", "cb_episode", "cb_pick", "search_and_show", "video_cmd",
]
