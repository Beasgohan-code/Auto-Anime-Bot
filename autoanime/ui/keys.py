"""Inline keyboard helpers with wzgram button styles (primary/success/danger/link)."""

from __future__ import annotations

import re

from wzgram.enums import ButtonStyle
from wzgram.types import InlineKeyboardButton, InlineKeyboardMarkup

PRIMARY = ButtonStyle.PRIMARY
SUCCESS = ButtonStyle.SUCCESS
DANGER = ButtonStyle.DANGER
LINK = ButtonStyle.LINK
DEFAULT = ButtonStyle.DEFAULT

_STYLES = {
    "primary": PRIMARY, "success": SUCCESS, "danger": DANGER,
    "link": LINK, "default": DEFAULT,
}

_SMALL = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ")
_TAGS = re.compile(r"(<[^>]+>|&[a-zA-Z0-9#]+;)")


def sc(text: str) -> str:
    """Small-caps styling; HTML tags and entities stay untouched."""
    parts = _TAGS.split(str(text))
    return "".join(p if i % 2 else p.lower().translate(_SMALL) for i, p in enumerate(parts))


_DANGER_WORDS = ("close", "cancel", "delete", "ban", "❌", "✖", "back", "◀", "home", "🏠", "🗑", "remove", "del")
_SUCCESS_WORDS = ("done", "download", "✅", "📥", "success", "add", "➕", "start", "search", "🔍", "join", "🔞",
                  "save", "📦", "next", "▶", "update", "check")


def auto_style(text: str) -> ButtonStyle:
    """Pick a button colour from its label (cancel/back -> danger, download/add -> success)."""
    low = str(text or "").lower()
    if any(w in low for w in _DANGER_WORDS):
        return DANGER
    if any(w in low for w in _SUCCESS_WORDS):
        return SUCCESS
    return PRIMARY


def _icon_and_label(label: str) -> tuple[str, str | None]:
    """The icon id for a button label + the label with that emoji removed.

    Telegram renders the button icon *next to* the label text, so the
    leading emoji must not stay in the label — that is how a button ends
    up showing the emoji twice.  A bot without Telegram Premium cannot
    send the icon at all; the classic retry in ``ui.send`` strips the icon
    from the markup in that case.
    """
    try:
        from autoanime.services.emoji import button_icon_and_label
    except Exception:  # noqa: BLE001
        return label, None
    return button_icon_and_label(label)


def btn(text: str, data: str | None = None, *, url: str | None = None,
        style: str | ButtonStyle | None = None, copy: str | None = None,
        raw: bool = False) -> InlineKeyboardButton:
    """Build one styled inline button.

    raw=True keeps the label exactly as given (titles, synopses, user text).
    copy=...  makes the button copy text (Bot API 10.x).
    When the label *starts* with a glyph that has a registered custom emoji,
    that glyph becomes the button icon and is removed from the label — the
    icon replaces it instead of rendering next to a second copy.
    """
    label = str(text) if raw else sc(text)
    st = _STYLES.get(style, style) if isinstance(style, str) else style
    if st is None and not url:
        st = auto_style(text)          # the reference implementation style: colour buttons by their label
    kw: dict = {}
    if st is not None:
        kw["style"] = st
    label, icon = _icon_and_label(label)
    if icon:
        kw["icon_custom_emoji_id"] = icon
    if url:
        kw["url"] = url
        kw.setdefault("style", PRIMARY)
        return InlineKeyboardButton(label, **kw)
    if copy is not None:
        kw["copy_text"] = str(copy)
        return InlineKeyboardButton(label, **kw)
    kw["callback_data"] = str(data or "noop")
    return InlineKeyboardButton(label, **kw)


def kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([list(r) for r in rows if r])


def row(*buttons) -> list[InlineKeyboardButton]:
    return [b for b in buttons if b is not None]
