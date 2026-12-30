"""Rich UI cards built with richgram (Bot API 10.x rich messages).

Every function returns an HTML string. `richgram.rich_send` renders it as a
native rich message and falls back to classic HTML when the client cannot
render rich blocks.
"""

from __future__ import annotations

from richgram import (
    rich_heading, rich_kv_table, rich_table, rich_note, rich_details,
    rich_hr, rich_footer, rich_list, rich_pre,
)

from config import BOT_NAME, VERSION, MAIN_CHANNEL_URL, SUPPORT_URL, QUALITIES
from autoanime.utils.formatting import (engine_bar, escape, progress_bar, truncate,
                                        human_size)
from autoanime.ui.keys import btn, kb, PRIMARY, SUCCESS, DANGER, DEFAULT, LINK
from autoanime.ui.templates import DIVIDER, SMALL_DIVIDER


def _shell(title: str, body: str, footer: str | None = None) -> str:
    parts = [rich_heading(title, 2), body]
    if footer:
        parts += [rich_hr(), rich_footer(footer)]
    return "".join(parts)


shell = _shell


# ---------------------------------------------------------------- home / help
def _poster_style_count() -> int:
    """The REAL number of poster styles — never a hard-coded claim."""
    try:
        import dataset
        return len(dataset.POSTERS)
    except Exception:  # noqa: BLE001
        return 0


def home_card(name: str, user_name: str, stats: dict) -> str:
    sites = int(stats.get("anime_sites", 0) or 0)
    qualities = len(QUALITIES)
    styles = _poster_style_count()
    # all segments are f-strings — a .format() on the concatenated atom
    # re-scanned the ALREADY-substituted user name and crashed /start for
    # anyone whose Telegram name contains '{' or '}'
    body = (
        f"<p>Hey <b>{escape(user_name)}</b> 👋 — welcome to <b>{escape(name)}</b>.</p>"
        f"<blockquote expandable>Search anime across <b>{sites} sites</b>, download "
        f"manhua as PDF/CBZ, grab <b>{qualities} qualities</b> of every episode, make "
        f"posters in {styles} styles, and auto-post new episodes to your "
        f"channel.</blockquote>"
        + rich_kv_table([
            ("🎬 Anime sources", str(stats.get("anime_sources", 0))),
            ("🏙️ Anime sites", str(stats.get("anime_sites", 0))),
            ("📚 Manga sources", str(stats.get("manga_sources", 0))),
            ("🔞 Tube sources", str(stats.get("tube_sources", 0))),
            ("👥 Users", str(stats.get("users", 0))),
            ("🎞️ Qualities", " · ".join(QUALITIES)),
            ("🤖 Version", VERSION),
        ], headers=["<b>Info</b>", "<b>Value</b>"])
        + rich_details("✨ What can I do?", rich_list([
            "<b>Anime</b> — send any anime name or use /anime",
            "<b>Manhua</b> — /manga &lt;name&gt; (PDF / CBZ)",
            f"<b>Tube</b> — /tube &lt;name|url&gt; (yt-dlp + {qualities} qualities)",
            f"<b>Posters</b> — /poster &lt;name&gt; ({styles} styles)",
            "<b>Schedule</b> — /ongoing (today's releases, IST)",
            "<b>Auto upload</b> — /track &lt;title&gt; or let the tracker work",
            "<b>Favorites &amp; ranges</b> — ❤ on a series, then download E1–E12 or all",
        ]))
    )
    return _shell(f"✦ {name} ✦", body, "Fast • Clean • Automated")


def home_buttons():
    return kb(
        [btn("🔍 Search Anime", "hint:anime", style=SUCCESS, raw=True),
         btn("📚 Search Manhua", "hint:manga", style=SUCCESS, raw=True)],
        [btn("🌐 Anime Sites", "animesources", style=PRIMARY, raw=True),
         btn("🔞 Hentai Tube", "hint:tube", style=SUCCESS, raw=True)],
        [btn("🎨 Posters", "hint:poster", style=PRIMARY, raw=True),
         btn("📅 Ongoing", "ongoing:0", style=PRIMARY, raw=True)],
        [btn("🗓️ Schedule", "schedule:0", style=PRIMARY, raw=True),
         btn("❤ Favorites", "favs:1", style=PRIMARY, raw=True)],
        [btn("⚙️ Settings", "settings", style=PRIMARY, raw=True),
         btn("📖 Help", "help", style=PRIMARY, raw=True)],
        [btn("📢 Channel", url=MAIN_CHANNEL_URL, style=PRIMARY, raw=True)],
    )


def help_card(commands: list[tuple[str, str]]) -> str:
    rows = [(f"<code>/{c}</code>", escape(d)) for c, d in commands]
    body = (
        "<p>Send an anime name in private chat to search. Commands below:</p>"
        + rich_table(["<b>Command</b>", "<b>What it does</b>"], rows)
        + rich_note("Tip: tap a quality button on any episode card to get that file in private chat.", expandable=True)
    )
    return _shell("📖 Help", body, f"{BOT_NAME} • {SUPPORT_URL}")


def help_buttons():
    return kb(
        [btn("🏠 Home", "home", style=PRIMARY),
         btn("📢 Channel", url=MAIN_CHANNEL_URL, style=PRIMARY)],
    )


# ------------------------------------------------------------------ searching
def no_results_card(query: str, answered: int = 0, total: int = 0) -> str:
    """Honest no-results card: when many sources never answered the
    failure is the network's, not the query's — say so."""
    advice = "Try a shorter name, another spelling, or the original Japanese title."
    if total and answered < total * 0.6:
        advice = (f"Only {answered} of {total} sources answered — many were slow "
                  f"or unreachable. Try again in a moment.")
    return simple_card(
        "❌ No results",
        f"Nothing found for <b>{escape(query)}</b>.<br/>{advice}",
    )


def system_strip(system: dict | None) -> str:
    """The ◈ SYSTEM CPU/RAM strip (shared by the encode engine and /stats)."""
    if not system or system.get("cpu_percent") is None or system.get("mem_percent") is None:
        return "<p>◈ SYSTEM n/a</p>"
    cpu = system.get("cpu_percent")
    mem = system.get("mem_percent")
    level = ("🔥 PEAK ●●●" if cpu >= 85 else "●●○" if cpu >= 50 else "●○○")
    mem_note = ""
    if system.get("mem_total_gb"):
        mem_note = f" ({system.get('mem_used_gb')}/{system['mem_total_gb']} GB)"
    return (
        f"<p>◈ SYSTEM {level}</p>"
        f"<p>CPU [{engine_bar(cpu, 8)}] {float(cpu):.1f}%</p>"
        f"<p>RAM [{engine_bar(mem, 8)}] {float(mem):.1f}%{escape(mem_note)}</p>"
    )


def search_header(query: str, count: int, providers: int, sites: int | None = None,
                  top: list[dict] | None = None) -> str:
    rows = [
        ("🔎 Matches", str(count)),
        ("🌐 Sources searched", str(providers)),
    ]
    if sites is not None:
        rows.append(("🏙️ Anime sites", str(sites)))
    top_block = ""
    if top:
        medals = ("🥇", "🥈", "🥉")
        top_block = rich_table(
            ["", "Title", "Source"],
            [[medals[i], f"<b>{escape(str(r.get('title', '?'))[:48])}</b>",
              escape(str(r.get("type") or r.get("provider") or "")) or "—"]
             for i, r in enumerate(top[:3])])
    if count <= 0:
        body = (
            f"<p>No matches for <b>“{escape(query)}”</b> across {providers} source(s).</p>"
            + rich_kv_table(rows)
            + rich_note("Try the original Japanese title, fewer words, "
                        "or check the spelling.", expandable=False)
        )
        return _shell("🔍 Anime search", body)
    body = (
        f"<p>Results for <b>“{escape(query)}”</b> — best matches first.</p>"
        + rich_kv_table(rows)
        + top_block
        + rich_note("🥇🥈🥉 top matches · tap a title to see episodes.", expandable=False)
    )
    return _shell("🔍 Anime search", body)


def episode_header(title: str, episodes: int, source: str) -> str:
    body = (
        f"<p><b>{escape(title)}</b></p>"
        + rich_kv_table([
            ("🎞️ Episodes", str(episodes)),
            ("🌐 Source", escape(source)),
        ])
        + rich_note("Pick an episode, then choose a quality.", expandable=False)
    )
    return _shell("📺 Episode list", body)


def quality_header(title: str, episode: str, season: str = "1") -> str:
    rows = []
    for i, key in enumerate(QUALITIES):
        rows.append((f"<b>{escape(key)}</b>", _quality_note(key)))
    body = (
        f"<p><b>{escape(title)}</b> — <b>Season {escape(season)} · Episode {escape(episode)}</b></p>"
        + rich_table(["<b>Quality</b>", "<b>Details</b>"], rows)
        + rich_note("Choose one quality, or download all 5 in one job.", expandable=True)
    )
    return _shell("🎚️ Choose quality", body)


def _quality_note(key: str) -> str:
    from autoanime.services.encoder import get_profile
    p = get_profile(key)
    return f"{p.height}p · {p.vcodec} · CRF {p.crf} · {p.audio_bitrate} AAC"


# -------------------------------------------------------------- episode cards
def progress_card(*, title: str, episode: str, stage: str, percent: float,
                  rows: list[tuple[str, str]], extra_note: str | None = None,
                  episode_label: str = "Episode") -> str:
    bar = progress_bar(percent, 16)
    body = (
        f"<p><b>{escape(title)}</b> — {escape(episode_label)} <b>{escape(episode)}</b></p>"
        + rich_pre(f"{bar} {percent:5.1f}%   {escape(stage)}")
        + rich_kv_table(rows)
    )
    if extra_note:
        body += rich_note(escape(extra_note), expandable=True)
    return _shell("⚙️ Processing", body)


def encode_engine_card(*, title: str, task_id: str, elapsed: float,
                       done: int, total: int, overall: float,
                       rows: list[dict], enc_active: int = 0,
                       up_active: int = 0, system: dict | None = None,
                       tick: int = 0, done_word: str = "Encoded") -> str:
    """The LIVE ENCODE ENGINE panel (owner mock): per-quality live table,
    done/failed rows with sizes, parallel note and a SYSTEM strip."""
    from autoanime.utils.formatting import engine_bar, fmt_elapsed, fmt_eta, sub_p
    spinner = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"[max(0, int(tick)) % 10]
    head = (
        f"<p><b>⚡ LIVE ENCODE ENGINE</b> {spinner}<br/>"
        f"<b>{escape(truncate(title, 70))}</b></p>"
        f"<p>▸ Task <b>#{escape(str(task_id))}</b> • Elapsed "
        f"<b>{fmt_elapsed(elapsed)}</b> • Done <b>{done}/{total}</b><br/>"
        f"[{engine_bar(overall, 12)}] {overall:.0f}% • Parallel {enc_active}×Enc"
        f" • ⚡{up_active}×Up</p>"
    )
    table_rows = []
    for r in rows or []:
        stage = str(r.get("stage", ""))
        label = sub_p(r.get("label", ""))
        if stage == "done":
            table_rows.append((f"✅ <b>{escape(label)}</b>", done_word,
                               human_size(r.get("size"))))
        elif stage == "failed":
            table_rows.append((f"✕ <b>{escape(label)}</b>", "Failed",
                               escape(str(r.get("error", ""))[:60])))
        elif stage in ("Enc", "Up"):
            pct = float(r.get("percent") or 0.0)
            detail = f"{stage} • {escape(str(r.get('speed') or '—'))}"
            if r.get("speedup"):
                detail += f" • {escape(str(r['speedup']))}"
            bd, bt = r.get("bytes_done"), r.get("bytes_total")
            if bd is not None and bt:
                detail += f" • {human_size(bd)}/~{human_size(bt)}"
            if stage == "Enc" and r.get("eta"):
                detail += f" • ETA {escape(str(r['eta']))}"
            table_rows.append((f"◐ <b>{escape(label)}</b>",
                               f"{engine_bar(pct, 10)} {pct:.0f}%", detail))
        else:  # waiting
            table_rows.append((f"◌ <b>{escape(label)}</b>", "waiting", "—"))
    sys_html = system_strip(system)
    body = (
        head
        + rich_table(["Quality", "Progress", "Detail"], table_rows)
        + sys_html
    )
    return _shell("⚡ Encode engine", body)


def done_card(*, title: str, season: str, episode: str, files: list[dict],
              synopsis: str = "", ep_key: str = "", channel_url: str = MAIN_CHANNEL_URL,
              support_url: str = SUPPORT_URL, episode_label: str = "Episode") -> str:
    rows = []
    for f in files:
        ok = "✅" if f.get("ok") else "❌"
        rows.append((
            f"{ok} <b>{escape(f.get('label', '?'))}</b>",
            escape(human_size(f.get("size"))) if f.get("ok") else escape(str(f.get("error", "failed"))[:60]),
        ))
    head = (f"<p><b>✦ {escape(title)} ✦</b><br/></p>" if episode_label == "Video"
            else f"<p><b>✦ {escape(title)} ✦</b><br/>Season <b>{escape(season)}</b> · Episode <b>{escape(episode)}</b></p>")
    body = head + rich_table(["<b>Quality</b>", "<b>File</b>"], rows)
    if synopsis:
        body += rich_note(f"“{escape(truncate(synopsis, 360))}”", expandable=True)
    body += rich_kv_table([("🎁 How to get", "Tap a quality button on this card — the file arrives in your private chat.")])
    return _shell("✅ Upload complete", body, f"{BOT_NAME} • {channel_url}")


def done_buttons(ep_key: str, available: list[int], channel_url: str = MAIN_CHANNEL_URL,
                 support_url: str = SUPPORT_URL):
    from autoanime.ui.templates import episode_card_buttons
    return episode_card_buttons(ep_key, available, channel_url, support_url)


# ------------------------------------------------------------- info / settings
MAX_CARD_CHARS = 3600   # Telegram's classic-HTML limit is 4096 (premium-emoji
                        # markup needs headroom on top)


def _capped_list(items: list[str], budget: int) -> list[str]:
    """Take as many items as fit into ``budget`` characters."""
    out: list[str] = []
    used = 0
    for item in items:
        cost = len(str(item)) + len("<li></li>")
        if used + cost > budget:
            break
        out.append(str(item))
        used += cost
    return out


def sources_card(manga_count: int, anime_names: list[str], manga_names: list[str],
                 tube_names: list[str] | None = None,
                 video_names: list[str] | None = None,
                 anime_site_count: int | None = None) -> str:
    """The /sources overview.

    The 146 anime sites are counted here but not listed — they are picked in
    the site picker (🌐 Anime Sites), which is where a long list belongs.
    """
    tube_names = tube_names or []
    video_names = video_names or []
    pairs = [
        ("🎬 Anime sources", f"<b>{len(anime_names)}</b>"),
        ("📚 Manga sources", f"<b>{manga_count}</b>"),
    ]
    if anime_site_count is not None:
        pairs.insert(1, ("🏙️ Anime sites", f"<b>{anime_site_count}</b>"))
    if video_names:
        pairs.append(("🎞️ Video sources", f"<b>{len(video_names)}</b>"))
    if tube_names:
        pairs.append(("🔞 Tube sources", f"<b>{len(tube_names)}</b>"))
    body = rich_kv_table(pairs)
    sections = [
        ("🎬 Anime sources", anime_names),
        ("📚 Manga sources", manga_names),
        ("🎞️ Video sources", video_names),
        ("🔞 Tube sources", tube_names),
    ]
    for title, items in sections:
        if not items:
            continue
        remaining = MAX_CARD_CHARS - len(body) - len(title) - 40
        if remaining < 60:
            break
        chunk = _capped_list(items, remaining)
        if not chunk:
            break
        hidden = len(items) - len(chunk)
        if hidden > 0:
            chunk = chunk + [f"… +{hidden} more"]
        body += rich_details(f"{title} ({len(items)})",
                             rich_list([escape(n) for n in chunk]))
    return _shell("🌐 Sources", body)


def anime_sources_card(rows: list[dict], selected: set[str], page: int = 1,
                       per_page: int = 12, total: int | None = None,
                       selected_label: str = "✅ Selected",
                       mark_on: str = "✅", mark_off: str = "▫️",
                       stats_line: str = "") -> str:
    """Anime-site picker (the vendored arena catalogue).

    ``total`` is the number of sites the bot can search; it stays visible
    even when it is zero, because "0 sites" is a real answer (the user
    switched every site off).  ``selected`` holds the ids that carry the
    ``mark_on`` glyph — the user's own picks for the public picker, the
    enabled sites for the owner panel.
    """
    enabled = sum(1 for r in rows if r["id"] in selected)
    start = max(0, (page - 1) * per_page)
    visible = rows[start:start + per_page]
    listing = []
    for r in visible:
        mark = mark_on if r["id"] in selected else mark_off
        health = {"good": "🟢", "shaky": "🟡", "down": "🔴"}.get(r.get("health", ""), "⚪")
        listing.append(f"{mark} {escape(r.get('label') or r.get('name') or r['id'])} {health}")
    body = (
        rich_kv_table([
            ("🌐 Sites", f"<b>{total if total is not None else len(rows)}</b>"),
            (selected_label, f"<b>{enabled}</b>"),
        ])
        + (rich_details(f"Page {page}", rich_list(listing)) if listing else "")
        + rich_note("Tap a site below to include or exclude it — searches use every selected site.",
                    expandable=False)
        + (rich_note(escape(stats_line), expandable=False) if stats_line else "")
    )
    return _shell("🌐 Anime sites", body)


def settings_card(title: str, pairs: list[tuple[str, str]], note: str | None = None) -> str:
    body = rich_kv_table(pairs)
    if note:
        body += rich_note(escape(note), expandable=True)
    return _shell(title, body)


def stats_card(pairs: list[tuple[str, str]], system: dict | None = None) -> str:
    body = rich_kv_table(pairs)
    if system:
        body += DIVIDER + system_strip(system)
    return _shell("📊 Stats", body)


def schedule_card(day_label: str, items: list[tuple[str, str, str]]) -> str:
    if not items:
        body = rich_note("No releases found for this day.")
    else:
        rows = [[escape(t), escape(title), f"EP {escape(ep)}"] for t, title, ep in items]
        body = rich_table(["<b>IST</b>", "<b>Title</b>", "<b>Episode</b>"], rows)
    return _shell(f"🗓️ Schedule — {escape(day_label)}", body)


def tracker_card(tracks: list[dict], track_all: bool) -> str:
    if tracks:
        body = rich_list([f"<b>{escape(t['title'])}</b>" for t in tracks])
    else:
        body = rich_note("No titles tracked yet. Use /track &lt;title&gt;.")
    body += rich_kv_table([("📡 Track all feed items", "Yes" if track_all else "No")])
    return _shell("📡 Ongoing tracker", body)


def fsub_card(channels, channel_title: str = "") -> str:
    """channels: list[(title, url)] or a single URL string (legacy)."""
    if isinstance(channels, str):
        channels = [(channel_title or "our channel", channels)]
    n = len(channels)
    if n <= 1:
        title = channels[0][0] if n else "our channel"
        body = (f"<p>Please join <b>{escape(title)}</b> to use this bot.</p>"
                + rich_note("Tap the button below, join, then press “✅ I Joined”."))
    else:
        body = (f"<p>Please join <b>{n}</b> channels to use this bot.</p>"
                + rich_list([escape(t) for t, _ in channels])
                + rich_note("Join every channel, then press “✅ I Joined”."))
    return _shell("🔒 Join required", body)


def fsub_buttons(channels):
    """channels: list[(title, url)] or a single URL string (legacy)."""
    if isinstance(channels, str):
        channels = [("Join Channel", channels)]
    rows = [[btn(f"📢 {title}"[:50], url=url, style=SUCCESS, raw=True)] for title, url in channels[:8]]
    rows.append([btn("✅ I Joined", "fsub:check", style=PRIMARY, raw=True)])
    return kb(*rows)


def banned_card() -> str:
    return _shell("🚫 Access blocked", "<p>You are banned from using this bot.</p>")


def poster_card(title: str, style_label: str, art_label: str, style_id: int) -> str:
    body = (
        f"<p><b>{escape(title)}</b></p>"
        + rich_kv_table([
            ("🎨 Style", escape(style_label)),
            ("🖼️ Art", escape(art_label)),
            ("🔢 Style id", f"{style_id} / 14"),
        ])
        + rich_note("Use ◀ ▶ to change style, or 🖼 to cycle posters / banners.")
    )
    return _shell("🎨 Anime poster", body)


def poster_buttons(token: str, style_id: int):
    return kb(
        [btn("◀ Style", f"pstyle:{token}:{(style_id - 2) % 14 + 1}", style=PRIMARY),
         btn(f"🎨 {style_id}/14", "noop", style=DEFAULT),
         btn("Style ▶", f"pstyle:{token}:{style_id % 14 + 1}", style=PRIMARY)],
        [btn("🖼 Next Art", f"part:{token}", style=SUCCESS, raw=True),
         btn("📁 PNG File", f"ppng:{token}", style=SUCCESS, raw=True)],
        [btn("📣 Post to Channel", f"pch:post:{token}", style=SUCCESS, raw=True),
         btn("🎨 Brand", "pch:brand", style=PRIMARY, raw=True)],
        [btn("🏠 Home", "home", style=DANGER)],
    )


# ----------------------------------------------------------------------- manga
def manga_card() -> str:
    return ""


def manga_search_header(query: str, count: int) -> str:
    body = (
        f"<p>Manhua / manga results for <b>“{escape(query)}”</b></p>"
        + rich_kv_table([("📚 Matches", str(count))])
        + rich_note("Pick a title to open its chapter list.")
    )
    return _shell("📚 Manhua search", body)


def manga_chapters_header(title: str, source: str, count: int) -> str:
    body = (
        f"<p><b>{escape(title)}</b></p>"
        + rich_kv_table([("🌐 Source", escape(source)), ("📖 Chapters", str(count))])
        + rich_note("Pick a chapter. The bot builds a PDF or CBZ for you.")
    )
    return _shell("📖 Chapters", body)


# ------------------------------------------------------------------ tube cards
def tube_search_header(query: str, count: int, sources: int | None = None) -> str:
    pairs = [("🔎 Matches", str(count))]
    if sources is not None:
        pairs.append(("🌐 Tube sources", str(sources)))
    body = (
        f"<p>Tube results for <b>“{escape(query)}”</b></p>"
        + rich_kv_table(pairs)
        + rich_note("Pick a video, then choose a quality. Every source is searched in parallel.")
    )
    return _shell("🔞 Tube search", body)


def tube_header(title: str, source: str, ext: str = "") -> str:
    pairs = [("🌐 Source", escape(source or "yt-dlp"))]
    if ext:
        pairs.append(("🎞️ Stream", escape(ext)))
    body = f"<p><b>{escape(title)}</b></p>" + rich_kv_table(pairs)
    return _shell("🔞 Tube video", body)


def tube_quality_header(title: str, source: str) -> str:
    rows = [(f"<b>{escape(key)}</b>", _quality_note(key)) for key in QUALITIES]
    body = (
        f"<p><b>{escape(title)}</b> — <b>{escape(source or 'yt-dlp')}</b></p>"
        + rich_table(["<b>Quality</b>", "<b>Details</b>"], rows)
        + rich_note("Choose one quality, or download all 5 in one job.")
    )
    return _shell("🎚️ Choose quality", body)


def parse_progress_line(stage_i: int = 0, total: int = 5) -> str:
    return progress_bar(stage_i / max(1, total) * 100)


def series_header(title: str, source: str, ep_count: int, meta: dict | None = None) -> str:
    """Anime detail header shown above the episode buttons."""
    pairs = [("🌐 Source", escape(source)), ("🎞️ Episodes", str(ep_count))]
    if meta:
        if meta.get("score"):
            pairs.append(("⭐ Score", f"{float(meta['score']) / 10:.1f} / 10"))
        if meta.get("year"):
            pairs.append(("📅 Year", escape(meta["year"])))
        if meta.get("format"):
            pairs.append(("📼 Format", escape(meta["format"])))
        if meta.get("status"):
            pairs.append(("📶 Status", escape(meta["status"])))
        if meta.get("genres"):
            pairs.append(("🏷️ Genres", escape(", ".join(meta["genres"][:4]))))
    body = f"<p><b>{escape(title)}</b></p>" + rich_kv_table(pairs)
    if meta and meta.get("synopsis"):
        body += rich_note(f"“{escape(truncate(meta['synopsis'], 320))}”", expandable=True)
    body += rich_note("Pick an episode, then choose a quality.", expandable=False)
    return _shell("🎬 Anime details", body)


def prompt_card(title: str, body: str) -> str:
    return _shell(title, f"<p>{body}</p>" + rich_note("Send the text in this chat.", expandable=False))


def status_line(ok: bool, text: str) -> str:
    """One consistent status indicator row (🟢 / 🔴 + escaped text)."""
    dot = "🟢" if ok else "🔴"
    return f"<p>{dot} {escape(text)}</p>"


def error_card(title: str, message: str, *, hint: str | None = None,
               footer: str | None = None) -> str:
    """The one consistent failure card: clear status, reason, next step."""
    body = f"<p>{escape(message)}</p>"
    if hint:
        body += rich_note(escape(hint), expandable=False)
    return _shell(f"❌ {escape(title)}", body, footer)


def empty_state_card(title: str, what: str, hint: str | None = None,
                     footer: str | None = None) -> str:
    """The one consistent empty state: what is missing, how to fix it."""
    body = f"<p>{escape(what)}</p>"
    if hint:
        body += rich_note(escape(hint), expandable=False)
    return _shell(f"✦ {escape(title)}", body, footer)


def simple_card(title: str, body: str, footer: str | None = None) -> str:
    return _shell(title, f"<p>{body}</p>", footer)


# ------------------------------------------------------- pass 4 channel cards
def favorites_card(items: list[dict], page: int = 1, per_page: int = 10) -> str:
    if not items:
        return _shell("❤ Favorites", "<p>No favorites yet.</p>"
                      + rich_note("Open any anime and tap “🤍 Add fav” to keep it here."))
    total_pages = max(1, (len(items) + per_page - 1) // per_page)
    page = max(1, min(page, total_pages))
    start = (page - 1) * per_page
    rows = []
    for it in items[start:start + per_page]:
        rows.append([f"<b>{escape(it['title'])}</b>",
                     escape(it.get("source") or it["provider"])])
    body = (rich_kv_table(rows)
            + rich_note(f"Page {page}/{total_pages} • tap a title to open its episodes."))
    return _shell("❤ Favorites", body)


def fsub_admin_card(channels: list[dict], status_lines: list[tuple[str, str]]) -> str:
    if channels:
        rows = []
        for ch in channels:
            mode = "join request" if str(ch.get("mode")) == "on" else "join channel"
            rows.append([f"<b>{escape(ch.get('title') or str(ch['chat_id']))}</b>",
                         f"<code>{ch['chat_id']}</code> • {mode}"])
        body = rich_kv_table(rows)
    else:
        body = rich_note("No force-sub channels yet. Add one with /fsubadd &lt;channel&gt;.")
    body += rich_kv_table(status_lines)
    return _shell("📡 Force-sub channels", body)


def user_channels_card(channels: list[dict], brand: str) -> str:
    pairs = [("🎨 Your brand", escape(brand or "—"))]
    if channels:
        rows = [[f"<b>{escape(c.get('title') or str(c['chat_id']))}</b>",
                 f"<code>{c['chat_id']}</code>"] for c in channels]
        body = rich_kv_table(pairs) + rich_table(["<b>Channel</b>", "<b>ID</b>"], rows)
    else:
        body = rich_kv_table(pairs) + rich_note("No channels yet. Add one with /addchnl &lt;channel&gt;.")
    return _shell("🗂️ Poster channels", body)


def mapped_card(mappings: list[dict]) -> str:
    if not mappings:
        return _shell("🗺️ Mapped channels",
                      "<p>No mapped channels yet.</p>"
                      + rich_note("Use /setmap &lt;channel&gt; &lt;anime name&gt; to map a series to its channel."))
    rows = []
    for m in mappings:
        link = ""
        if m.get("username"):
            link = f"t.me/{m['username']}"
        elif m.get("invite_link"):
            link = "private invite"
        rows.append([escape(m["anime_key"]), f"{escape(m.get('title') or m['chat_id'])} ({link or m['chat_id']})"])
    body = rich_table(["<b>Anime</b>", "<b>Channel</b>"], rows) + rich_note(
        "New episodes of a mapped anime go to its channel. The main channel shows a 📥 Download button.")
    return _shell("🗺️ Mapped channels", body)


def range_prompt_card(title: str, count: int, *, max_count: int = 100, manga: bool = False) -> str:
    unit = "chapters" if manga else "episodes"
    body = (
        f"<p><b>{escape(title)}</b> — {count} {unit}</p>"
        + rich_note("Send a range: <code>1-12</code>, <code>5-</code> or <code>all</code>."
                    f" Max {max_count} {unit} per request.")
    )
    return _shell("🔢 Batch range", body)


def brand_card(brand: str) -> str:
    return _shell("🎨 Poster brand", f"<p>Current brand: <b>{escape(brand or '—')}</b></p>"
                  + rich_note("Send the new brand text, e.g. <code>My Anime World</code>. "
                              "It is drawn on every poster you make."))


def channel_pick_card(channels: list[dict], has_poster: bool) -> str:
    if not channels:
        return _shell("📣 Post to channel",
                      "<p>You have no channels yet.</p>"
                      + rich_note("Add one with /addchnl &lt;@channel or link&gt;, then come back."))
    rows = [[f"<b>{escape(c.get('title') or str(c['chat_id']))}</b>", f"<code>{c['chat_id']}</code>"]
            for c in channels]
    note = "Pick the channel that will get the poster." if has_poster else \
        "Pick a channel. Render a poster first (/poster) to post the image, or send text to post a text card."
    return _shell("📣 Post to channel", rich_kv_table(rows) + rich_note(note))


def engines_card(stats: dict, avail: dict[str, tuple[bool, str]], order_note: str = "") -> str:
    """Per-engine download health: availability, wins, failures, last error."""
    rows = []
    for name, info in stats.get("engines", {}).items():
        ok, detail = avail.get(name, (False, "unknown"))
        ok_n = int(info.get("success", 0))
        fail_n = int(info.get("failure", 0))
        total = ok_n + fail_n
        rate = f"{ok_n / total * 100:.0f}%" if total else "—"
        rows.append([
            f"<b>{escape(name)}</b>",
            "✅" if ok else "❌",
            f"{ok_n} / {fail_n}",
            rate,
            escape((info.get("last_error") or "—")[:48]),
        ])
    body = rich_table(["<b>Engine</b>", "<b>Here</b>", "<b>Win / Fail</b>", "<b>Rate</b>", "<b>Last error</b>"], rows)
    avail_rows = [[f"<b>{escape(name)}</b>", "✅" if ok else "❌", escape(detail[:52])]
                  for name, (ok, detail) in avail.items()]
    body += rich_table(["<b>Engine</b>", "<b>Ready</b>", "<b>Detail</b>"], avail_rows)
    note = f"Last winner: <b>{escape(stats.get('last_win') or '—')}</b>."
    if order_note:
        note += " " + escape(order_note)
    return _shell("🚀 Download engines", body + rich_note(note))
