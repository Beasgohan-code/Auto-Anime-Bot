"""Premium / custom Telegram emoji support.

Telegram lets a bot use a *custom* emoji (a "premium" emoji) in a message
when the bot owns the matching emoji set (or the account has Telegram
Premium).  The custom emoji is addressed by its numeric id and is written in
the message body as::

    <tg-emoji emoji-id="5368324170671202286">🔥</tg-emoji>

``richgram`` understands that tag and turns it into a custom-emoji entity.
When the message has to be delivered as a classic message — the bot may not
be allowed to use the emoji set, or the client cannot render rich blocks —
``richgram`` strips the wrapper and keeps the standard emoji, so the message
still reads correctly.

This module keeps the glyph → emoji-id mapping, loads it from the database
(and from ``PREMIUM_EMOJI`` in the environment) and applies it to outgoing
text.  A glyph with no mapping is left exactly as it is, which is the
standard-emoji fallback.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

log = logging.getLogger("autoanime.emoji")

# The wrapper richgram understands.
EMOJI_TAG = '<tg-emoji emoji-id="{emoji_id}">{glyph}</tg-emoji>'

# Any existing custom-emoji wrapper — used to avoid double wrapping.
_WRAPPED_RE = re.compile(r"<(?:tg-)?emoji\s+(?:emoji-)?id=\"[^\"]*\"\s*>", re.I)

# A mapping cache: {glyph: emoji_id}.  Never mutated in place; replaced whole.
_MAP: dict[str, str] = {}

# Loaded from the environment at import time (DB values win later).
_CONFIG_MAP: dict[str, str] = {}


def _parse_env(raw: str) -> dict[str, str]:
    """Parse ``PREMIUM_EMOJI``.

    Accepts either JSON (``{"🔥": "5368..."}``) or a compact list of
    ``glyph=emoji_id`` pairs separated by ``;`` or newlines.
    """
    raw = (raw or "").strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError:
            log.warning("PREMIUM_EMOJI is not valid JSON — ignoring")
            return {}
        if isinstance(data, dict):
            return {str(k): str(v).strip() for k, v in data.items() if str(v).strip()}
        return {}
    out: dict[str, str] = {}
    for chunk in re.split(r"[;\n]+", raw):
        chunk = chunk.strip()
        if not chunk or "=" not in chunk:
            continue
        glyph, _, emoji_id = chunk.rpartition("=")
        glyph = glyph.strip()
        emoji_id = emoji_id.strip()
        if glyph and emoji_id:
            out[glyph] = emoji_id
    return out


def _load_env() -> dict[str, str]:
    return _parse_env(os.getenv("PREMIUM_EMOJI", ""))


def current_map() -> dict[str, str]:
    """The active mapping: {glyph: emoji_id}."""
    return dict(_MAP)


def emoji_id_for(glyph: str) -> str | None:
    """The custom emoji id registered for a glyph (None = use the standard emoji)."""
    if not glyph:
        return None
    return _MAP.get(glyph)


def apply(text: str) -> str:
    """Wrap every registered glyph in ``<tg-emoji>``.

    Text without a registered glyph is returned unchanged, which is the
    standard-emoji fallback.
    """
    if not text or not _MAP:
        return text
    body = str(text)
    if _WRAPPED_RE.search(body):
        return body
    for glyph, emoji_id in _MAP.items():
        if glyph and emoji_id and glyph in body:
            body = body.replace(glyph, EMOJI_TAG.format(emoji_id=emoji_id, glyph=glyph))
    return body


def strip(text: str) -> str:
    """Remove custom-emoji wrappers, leaving the standard emoji behind."""
    if not text:
        return text
    return re.sub(
        r"<(?:tg-)?emoji\s+(?:emoji-)?id=\"[^\"]*\"\s*>(.*?)</(?:tg-)?emoji>",
        r"\1",
        str(text),
        flags=re.I | re.S,
    )


def button_icon(text: str) -> str | None:
    """The custom emoji id to use as a button icon for a label.

    The first glyph in the label that has a mapping wins; otherwise the
    standard emoji is used by the button itself.
    """
    if not text or not _MAP:
        return None
    for char in str(text):
        emoji_id = _MAP.get(char)
        if emoji_id:
            return emoji_id
    return None


def set_mapping(mapping: dict[str, str]) -> None:
    """Replace the in-memory mapping (used after loading from the database)."""
    global _MAP
    _MAP = {str(k): str(v).strip() for k, v in (mapping or {}).items() if str(v).strip()}


def merge_mapping(mapping: dict[str, str]) -> None:
    """Merge more mappings into the active one."""
    global _MAP
    merged = dict(_MAP)
    for glyph, emoji_id in (mapping or {}).items():
        if str(emoji_id).strip():
            merged[str(glyph)] = str(emoji_id).strip()
    _MAP = merged


async def load_from_db() -> dict[str, str]:
    """Load the mapping from the database, seeded by the environment."""
    global _CONFIG_MAP
    _CONFIG_MAP = _load_env()
    stored: dict[str, str] = {}
    try:
        from autoanime import db as db_module
        stored = await db_module.db.all_premium_emoji()
    except Exception as exc:  # noqa: BLE001
        log.debug("premium emoji table unavailable: %s", exc)
    merged = dict(_CONFIG_MAP)
    merged.update(stored)
    set_mapping(merged)
    log.info("premium emoji: %d mapping(s) active", len(_MAP))
    return current_map()


async def set_emoji(glyph: str, emoji_id: str) -> bool:
    """Register one glyph → emoji-id pair (persisted in the database)."""
    glyph = str(glyph or "").strip()
    emoji_id = str(emoji_id or "").strip()
    if not glyph or not emoji_id:
        return False
    from autoanime import db as db_module
    await db_module.db.set_premium_emoji(glyph, emoji_id)
    merge_mapping({glyph: emoji_id})
    return True


async def remove_emoji(glyph: str) -> bool:
    """Remove one mapping (returns True when a row was deleted)."""
    glyph = str(glyph or "").strip()
    if not glyph:
        return False
    from autoanime import db as db_module
    deleted = await db_module.db.delete_premium_emoji(glyph)
    global _MAP
    remaining = {k: v for k, v in _MAP.items() if k != glyph}
    _MAP = remaining
    return bool(deleted)


async def refresh() -> dict[str, str]:
    """Re-read the mapping from the database."""
    return await load_from_db()


def summary() -> str:
    """One-line summary for the owner panel."""
    if not _MAP:
        return "none"
    return " · ".join(f"{g}={v}" for g, v in sorted(_MAP.items())[:12])


__all__ = [
    "EMOJI_TAG", "apply", "button_icon", "current_map", "emoji_id_for",
    "load_from_db", "merge_mapping", "refresh", "remove_emoji", "set_emoji",
    "set_mapping", "strip", "summary",
]
