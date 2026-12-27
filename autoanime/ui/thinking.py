"""Telegram-style "thinking" placeholder for long searches.

A search used to show one static "Searching…" card until the results
arrived, which reads as frozen.  This helper drives the card with a
spinner, rotating status lines and a live elapsed timer while the search
coroutine runs — the card visibly thinks, then the caller finishes it
with the results via ``panel.finish(...)``.
"""

from __future__ import annotations

import asyncio
import time

from autoanime.ui.send import LivePanel
from autoanime.utils.formatting import escape

#: Braille spinner frames (classic terminal "thinking" dots).
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

#: Status lines that rotate while the search runs.
PHASES = (
    "Scanning every source…",
    "Asking the providers…",
    "Fanning out across the sites…",
    "Collecting matches…",
    "Ranking the best titles…",
    "Almost there…",
)


def thinking_card(label: str, query: str, tick: int = 0,
                  elapsed: float | None = None) -> str:
    """One frame of the animated "thinking" card."""
    spinner = SPINNER[tick % len(SPINNER)]
    phase = PHASES[tick % len(PHASES)]
    dots = "·" * (1 + tick % 3)
    timer = f"<code>{elapsed:.0f}s</code> · " if elapsed else ""
    body = (
        f"<p>{spinner}  Thinking{dots}  {timer}<i>{phase}</i></p>"
        f"<blockquote>Looking for <b>“{escape(query)}”</b></blockquote>"
    )
    from autoanime.ui import cards
    return cards.shell(f"{spinner} {label}", body,
                       "Live search — this card updates itself")


async def run_thinking(client, chat_id: int, label: str, query: str,
                       coro, min_interval: float = 1.4):
    """Run ``coro`` behind an animated thinking card.

    Returns ``(panel, result)`` — the caller finishes the panel with the
    results card.  If the coroutine raises, an error card replaces the
    thinking frame and the exception propagates (the command router logs
    it), so no card is ever left frozen.
    """
    panel = LivePanel(client, chat_id, thinking_card(label, query, 0),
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
            await panel.update(
                thinking_card(label, query, tick, time.monotonic() - started),
                force=True)
        return panel, await task
    except Exception as exc:  # noqa: BLE001
        from autoanime.ui import cards
        await panel.finish(cards.simple_card(
            "❌ Search failed", escape(str(exc)[:200])))
        raise


__all__ = ["PHASES", "SPINNER", "run_thinking", "thinking_card"]
