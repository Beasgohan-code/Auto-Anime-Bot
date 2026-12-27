"""Send / edit rich messages and live progress panels."""

from __future__ import annotations

import asyncio
import logging
import time

from richgram import rich_send, rich_edit

log = logging.getLogger("autoanime.ui")


def _premium(html: str) -> str:
    """Swap registered glyphs for custom (premium) emoji where possible.

    ``richgram`` strips the wrapper when the message is delivered as a
    classic message, so a glyph with no mapping simply stays a standard
    emoji.
    """
    try:
        from autoanime.services.emoji import apply as _apply
    except Exception:  # noqa: BLE001
        return html
    try:
        return _apply(html)
    except Exception as exc:  # noqa: BLE001
        log.debug("premium emoji swap failed: %s", exc)
        return html


def _classic(html: str) -> str:
    """Undo the custom-emoji wrapping, keeping the standard emoji.

    Telegram refuses a custom emoji the bot is not allowed to use, so the
    message has to be retried without the wrapper before the card can be
    delivered at all.
    """
    try:
        from autoanime.services.emoji import strip as _strip
    except Exception:  # noqa: BLE001
        return html
    try:
        return _strip(html)
    except Exception as exc:  # noqa: BLE001
        log.debug("premium emoji strip failed: %s", exc)
        return html


_BUTTON_ATTRS = ("text", "callback_data", "url", "copy_text", "style", "web_app",
                 "login_url", "switch_inline_query", "switch_inline_query_current_chat")


def _iconless_button(button):
    """A copy of ``button`` without ``icon_custom_emoji_id``."""
    from wzgram.types import InlineKeyboardButton

    kw = {}
    for attr in _BUTTON_ATTRS:
        value = getattr(button, attr, None)
        if value is not None and value is not False:
            kw[attr] = value
    return InlineKeyboardButton(**kw)


def _plain_markup(markup):
    """Strip button icons from a markup for a classic (non-premium) retry.

    A bot without Telegram Premium cannot send custom-emoji button icons —
    Telegram rejects the whole message, not just the icon.  The retry
    therefore rebuilds the keyboard without them.
    """
    if markup is None:
        return None
    rows = getattr(markup, "inline_keyboard", None)
    if not rows:
        return markup
    if not any(getattr(b, "icon_custom_emoji_id", None) for r in rows for b in r):
        return markup
    try:
        from wzgram.types import InlineKeyboardMarkup
        return InlineKeyboardMarkup(
            [[_iconless_button(b) for b in r] for r in rows])
    except Exception as exc:  # noqa: BLE001
        log.debug("icon strip failed: %s", exc)
        return markup


async def send_card(client, chat_id: int, html: str, reply_markup=None,
                    *, reply_to: int | None = None):
    """Send a rich (or classic HTML fallback) message. Never raises."""
    html = _premium(html)
    try:
        return await rich_send(
            client, chat_id, html,
            reply_markup=reply_markup,
            reply_to_message_id=reply_to,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("send_card failed on %s: %s", chat_id, exc)
        # A custom emoji the bot may not use is the most common reason for
        # a rejected card — retry once with the plain emoji.
        try:
            return await rich_send(
                client, chat_id, _classic(html),
                reply_markup=_plain_markup(reply_markup),
                reply_to_message_id=reply_to,
            )
        except Exception as exc2:  # noqa: BLE001
            log.warning("send_card fallback failed on %s: %s", chat_id, exc2)
        try:
            return await client.send_message(chat_id, "⚠️ Could not render this card.", reply_markup=reply_markup)
        except Exception:
            # every path failed — surface the original error to the owner,
            # otherwise the failure is completely silent
            try:
                from autoanime.services.errorlog import report_error
                await report_error("Card could not be sent", exc,
                                   context={"Chat": chat_id})
            except Exception:  # noqa: BLE001
                pass
            return None


async def edit_card(client, chat_id: int, message_id: int, html: str, reply_markup=None) -> bool:
    """Edit a rich/HTML card in place. Never raises.

    Returns True when an edit actually landed, so callers (LivePanel) can
    recover from dead panels and lost transitions.
    """
    html = _premium(html)
    try:
        await rich_edit(client, chat_id=chat_id, message_id=message_id,
                        html_text=html, reply_markup=reply_markup)
        return True
    except Exception as exc:  # noqa: BLE001
        wait = getattr(exc, "value", None)
        if type(exc).__name__ == "FloodWait" and isinstance(wait, (int, float)) \
                and 0 < wait <= 30:
            try:
                await asyncio.sleep(wait)
                await rich_edit(client, chat_id=chat_id, message_id=message_id,
                                html_text=html, reply_markup=reply_markup)
                return True
            except Exception:  # noqa: BLE001
                pass
        log.debug("edit_card failed: %s", exc)
        try:
            await rich_edit(client, chat_id=chat_id, message_id=message_id,
                            html_text=_classic(html),
                            reply_markup=_plain_markup(reply_markup))
            return True
        except Exception as exc2:  # noqa: BLE001
            log.debug("edit_card fallback failed: %s", exc2)
            return False


async def answer_cb(callback, text: str | None = None, alert: bool = False) -> None:
    try:
        await callback.answer(text, show_alert=alert)
    except Exception:
        pass


class LivePanel:
    """A message edited in place while a long job runs (throttled)."""

    def __init__(self, client, chat_id: int, html: str, reply_markup=None,
                 min_interval: float = 3.0):
        self.client = client
        self.chat_id = chat_id
        self.html = html
        self.reply_markup = reply_markup
        self.message = None
        self.message_id: int | None = None
        self.min_interval = min_interval
        self._last_at = 0.0
        self._last_html = ""
        self._recreates = 0

    async def start(self, html: str | None = None, reply_markup=None):
        if html:
            self.html = html
        if reply_markup is not None:
            self.reply_markup = reply_markup
        self.message = await send_card(self.client, self.chat_id, self.html, self.reply_markup)
        if self.message is not None:
            self.message_id = getattr(self.message, "id", None)
        self._last_html = self.html
        self._last_at = time.monotonic()
        return self.message

    async def update(self, html: str, *, force: bool = False, reply_markup=None) -> None:
        if html == self._last_html and not force:
            return
        now = time.monotonic()
        if not force and now - self._last_at < self.min_interval:
            return
        self._last_at = now
        self._last_html = html
        self.html = html
        if reply_markup is not None:
            self.reply_markup = reply_markup
        if self.message_id is None:
            await self.start(html, reply_markup)
            return
        ok = await edit_card(self.client, self.chat_id, self.message_id, html, self.reply_markup)
        if not ok:
            # the panel message is gone or permanently uneditable — move the
            # panel to a fresh message instead of going dark
            if self._recreates < 2:
                self._recreates += 1
                try:
                    await self.start(html, reply_markup)
                    return
                except Exception:  # noqa: BLE001
                    pass
            # recreate failed / exhausted: allow the next update to retry
            # this exact content so a stage transition is never lost
            self._last_html = ""

    async def finish(self, html: str | None = None, reply_markup=None) -> None:
        await self.update(html or self.html, force=True, reply_markup=reply_markup)
