"""The official "thinking" placeholder for long operations.

Telegram's Bot API 10.x rich messages ship a dedicated ``<tg-thinking>``
block — the animated processing indicator official clients render while a
bot works.  richgram routes any message containing that rich-only tag
through ``sendRichMessage`` (the native path) and strips it again on the
classic fallback, so a client without rich support simply sees the text.

The card around the indicator keeps a rotating status line and a live
elapsed timer so the card visibly progresses even on classic clients;
the caller finishes it with the results via ``panel.finish(...)``.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict

import richgram

from autoanime.ui.send import LivePanel
from autoanime.utils.formatting import escape

#: Status lines that rotate while the operation runs.
PHASES = (
    "Scanning every source…",
    "Asking the providers…",
    "Fanning out across the sites…",
    "Collecting matches…",
    "Ranking the best titles…",
    "Almost there…",
)


class LiveBoard:
    """Grouped ``# / Title / Sites`` board for the live search card.

    Handlers feed raw rows (``(title, site_name, adult)`` tuples) as
    providers answer; the board groups them by normalised title, ranks
    groups best-match first (most sites breaking ties) and renders the
    ranked table — the same shape the results card uses.
    """

    def __init__(self, query: str, total: int = 0, cap: int = 8):
        self.query = str(query or "")
        self.total = max(0, int(total))
        self.cap = max(1, int(cap))
        self._answered = 0
        self._groups: "OrderedDict[str, dict]" = OrderedDict()

    def add(self, rows) -> None:
        """Record hits: rows = iterable of (title, site_name, adult)."""
        from autoanime.services.anime_search import _title_key
        for title, site, adult in rows or ():
            key = _title_key(str(title or ""))
            if not key:
                continue
            group = self._groups.get(key)
            if group is None:
                group = self._groups[key] = {"title": str(title).strip(), "sites": []}
            site_name = str(site or "").strip()
            if site_name and site_name not in [n for n, _a in group["sites"]]:
                group["sites"].append((site_name, bool(adult)))

    def provider_done(self) -> None:
        """One provider answered (result or failure)."""
        self._answered += 1

    def _ranked(self) -> list[dict]:
        from autoanime.services.anime_search import _match_score
        from autoanime.services.anime_search import _title_key as tk
        qk = tk(self.query)
        scored = []
        for i, (key, group) in enumerate(self._groups.items()):
            scored.append((-_match_score(qk, key), -len(group["sites"]), i, key, group))
        scored.sort(key=lambda t: t[:4])
        return [g for *_, g in scored]

    def table_rows(self) -> list[tuple[int, str, str]]:
        """(rank, title, sites) rows — PLAIN text (the tgui table escapes)."""
        from autoanime.ui.tgui import extract_title, trunc
        rows = []
        for rank, group in enumerate(self._ranked()[: self.cap], 1):
            names = [n for n, _a in group["sites"] if n]
            shown = ", ".join(names[:3])
            if len(names) > 3:
                shown += f" +{len(names) - 3}"
            adult = any(a for _n, a in group["sites"])
            title = trunc(extract_title(group["title"]), 38)
            title += " ·18" if adult else ""
            rows.append((rank, title, shown))
        return rows

    def answered_count(self) -> int:
        return self._answered

    def answered_line(self) -> str:
        if self.total:
            return f"{self._answered} of {self.total} sites have answered"
        return f"{self._answered} sites have answered"


def processing_card(label: str, query: str, tick: int = 0,
                    elapsed: float | None = None,
                    live_rows: list[tuple[str, str, str]] | None = None,
                    table_rows: list[tuple[int, str, str]] | None = None,
                    answered_line: str | None = None) -> str:
    """One frame of the official "thinking" card (Bot API 10.x rich).

    ``table_rows`` is the grouped results board — (rank, title, sites)
    rows from :class:`LiveBoard` — rendered as a rich table so the user
    watches results assemble.  ``live_rows`` is the legacy per-source
    progress board ((icon, name, note) tuples) kept for compatibility.
    """
    phase = PHASES[tick % len(PHASES)]
    timer = f" · <code>{elapsed:.0f}s</code>" if elapsed else ""
    body = (
        richgram.rich_thinking()
        + f"<p><mark>{escape(label)}</mark>{timer}</p>"
        + f"<blockquote expandable>“{escape(query)}”</blockquote>"
        + f"<p><i>{phase}</i></p>"
    )
    if table_rows is not None:
        if answered_line:
            body += f"<p><i>{escape(answered_line)}</i></p>"
        if table_rows:
            body += richgram.rich_table(
                ["#", "Title", "Sites"],
                [[escape(str(rank)), escape(str(title)), escape(str(sites))]
                 for rank, title, sites in table_rows])
        else:
            body += "<p><i>Waiting for the first sites to answer…</i></p>"
    elif live_rows:
        shown = live_rows[:8]
        body += richgram.rich_list([
            f"{icon} <b>{escape(name)}</b>" + (f" — {escape(note)}" if note else "")
            for icon, name, note in shown
        ])
        if len(live_rows) > 8:
            body += f"<p>… +{len(live_rows) - 8} more sources</p>"
    return (richgram.rich_heading("⚙ Processing", 2) + body
            + richgram.rich_footer("Live — this card updates itself"))


# backwards-compatible alias (older callers / tests)
def thinking_card(label: str, query: str, tick: int = 0,
                  elapsed: float | None = None) -> str:
    return processing_card(label, query, tick, elapsed)


def search_frame(query: str, tick: int = 0, elapsed: float | None = None,
                 table_rows: list[tuple[int, str, str]] | None = None,
                 answered_line: str | None = None,
                 live_rows: list[tuple[str, str, str]] | None = None) -> str:
    """One frame of the reference UI-style search status: a plain
    ``⋯ Searching ALL sources for: …`` edit that fills in with the live
    results table — no processing-card chrome (no heading, no spinner
    phases, no thinking tag, no footer)."""
    body = f'<blockquote expandable>⋯ Searching ALL sources for: <b>{escape(str(query))}</b>…</blockquote>'
    if answered_line:
        body += f"<p><i>{escape(answered_line)}</i></p>"
    if table_rows:
        from autoanime.ui import tgui
        body += richgram.rich_table(
            ["#", "Title", "Sites"],
            [[escape(str(rank)), escape(str(title)), escape(str(sites))]
             for rank, title, sites in table_rows])
    elif table_rows is not None and not table_rows:
        body += "<p><i>Waiting for the first sites to answer…</i></p>"
    elif live_rows:
        shown = live_rows[:8]
        body += richgram.rich_list([
            f"{icon} <b>{escape(name)}</b>" + (f" — {escape(note)}" if note else "")
            for icon, name, note in shown
        ])
        if len(live_rows) > 8:
            body += f"<p>… +{len(live_rows) - 8} more sources</p>"
    return body


async def run_search(client, chat_id: int, query: str, coro,
                     min_interval: float = 1.6, live_rows_fn=None):
    """Run a search behind the reference UI-style status frame (no
    processing card).  Returns ``(panel, result)`` like
    :func:`run_processing`."""
    def frame(query_str, tick, elapsed, table_rows=None, answered_line=None,
              live_rows=None):
        return search_frame(query, tick, elapsed, table_rows=table_rows,
                            answered_line=answered_line, live_rows=live_rows)
    return await _run_live(client, chat_id, f"Search crashed: {query}", coro,
                           frame, min_interval=min_interval,
                           live_rows_fn=live_rows_fn)


async def _run_live(client, chat_id: int, error_title: str, coro, frame_fn,
                    min_interval: float = 1.6, live_rows_fn=None):
    """Shared streaming loop: render ``frame_fn`` while ``coro`` runs."""
    from autoanime.services.errorlog import report_error

    panel = LivePanel(client, chat_id, frame_fn("", 0, None), min_interval=min_interval)
    await panel.start()
    task = asyncio.ensure_future(coro)
    started = time.monotonic()
    tick = 0
    try:
        while not task.done():
            await asyncio.sleep(min_interval)
            if task.done():
                break
            tick += 1
            table = None
            answered = None
            rows = None
            if live_rows_fn is not None:
                try:
                    data = live_rows_fn() or []
                except Exception:  # noqa: BLE001
                    data = None
                if isinstance(data, LiveBoard):
                    table = data.table_rows()
                    answered = data.answered_line()
                else:
                    rows = list(data or [])
            await panel.update(
                frame_fn("", tick, time.monotonic() - started,
                         table_rows=table, answered_line=answered,
                         live_rows=rows),
                force=True)
        return panel, await task
    except Exception as exc:  # noqa: BLE001
        from autoanime.ui import cards
        await panel.finish(cards.simple_card(
            "❌ Failed", escape(str(exc)[:200])))
        await report_error(error_title, exc, chat_id=chat_id)
        raise


async def run_processing(client, chat_id: int, label: str, query: str,
                         coro, min_interval: float = 1.6,
                         live_rows_fn=None):
    """Run ``coro`` behind the official thinking card.

    Returns ``(panel, result)`` — the caller finishes the panel with the
    results card.  If the coroutine raises, an error card replaces the
    frame, the failure is reported to the owner and the exception
    propagates (the command router logs it).
    """
    def frame(_q, tick, elapsed, table_rows=None, answered_line=None, live_rows=None):
        return processing_card(label, query, tick, elapsed,
                               live_rows=live_rows, table_rows=table_rows,
                               answered_line=answered_line)
    return await _run_live(client, chat_id, f"{label} crashed", coro,
                           frame, min_interval=min_interval,
                           live_rows_fn=live_rows_fn)


#: legacy name kept so existing call sites keep working
run_thinking = run_processing


__all__ = ["PHASES", "processing_card", "run_processing", "run_thinking",
           "thinking_card"]
