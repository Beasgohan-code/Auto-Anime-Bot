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


def processing_card(label: str, query: str, tick: int = 0,
                    elapsed: float | None = None,
                    live_rows: list[tuple[str, str, str]] | None = None) -> str:
    """One frame of the official "thinking" card (Bot API 10.x rich).

    ``live_rows`` is the real per-source progress board — (icon, name,
    note) tuples like ("✅", "Hianime", "12 hits") — rendered while the
    sources answer, so the user watches the search happen.
    """
    phase = PHASES[tick % len(PHASES)]
    timer = f" · <code>{elapsed:.0f}s</code>" if elapsed else ""
    body = (
        richgram.rich_thinking()
        + f"<p><mark>{escape(label)}</mark>{timer}</p>"
        + f"<blockquote expandable>“{escape(query)}”</blockquote>"
        + f"<p><i>{phase}</i></p>"
    )
    if live_rows:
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


async def run_processing(client, chat_id: int, label: str, query: str,
                         coro, min_interval: float = 1.6,
                         live_rows_fn=None):
    """Run ``coro`` behind the official thinking card.

    Returns ``(panel, result)`` — the caller finishes the panel with the
    results card.  If the coroutine raises, an error card replaces the
    frame, the failure is reported to the owner and the exception
    propagates (the command router logs it).
    """
    from autoanime.services.errorlog import report_error

    panel = LivePanel(client, chat_id, processing_card(label, query, 0),
                      min_interval=min_interval)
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
            rows = None
            if live_rows_fn is not None:
                try:
                    rows = list(live_rows_fn() or [])
                except Exception:  # noqa: BLE001
                    rows = None
            await panel.update(
                processing_card(label, query, tick, time.monotonic() - started,
                                live_rows=rows),
                force=True)
        return panel, await task
    except Exception as exc:  # noqa: BLE001
        from autoanime.ui import cards
        await panel.finish(cards.simple_card(
            "❌ Failed", escape(str(exc)[:200])))
        await report_error(f"{label} crashed", exc, chat_id=chat_id)
        raise


#: legacy name kept so existing call sites keep working
run_thinking = run_processing


__all__ = ["PHASES", "processing_card", "run_processing", "run_thinking",
           "thinking_card"]
