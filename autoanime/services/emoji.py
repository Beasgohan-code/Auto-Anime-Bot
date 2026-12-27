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

Matching is *sequence aware*: an emoji is not always a single code point.
``⏱️`` is ``U+23F1 U+FE0F``, ``👨‍👩‍👦`` is a ZWJ sequence and ``👍🏽`` carries a
skin-tone modifier.  The tokenizer below groups those code points into one
cluster, so a mapping registered for the whole cluster matches, and the
fallback text is preserved byte for byte.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Iterator

log = logging.getLogger("autoanime.emoji")

# The wrapper richgram understands.
EMOJI_TAG = '<tg-emoji emoji-id="{emoji_id}">{glyph}</tg-emoji>'

# Any existing custom-emoji wrapper — used to avoid double wrapping.
_WRAPPED_RE = re.compile(r"<(?:tg-)?emoji\s+(?:emoji-)?id=\"[^\"]*\"\s*>", re.I)

# The matching closing tag of a custom-emoji wrapper.
_CLOSE_RE = re.compile(r"</(?:tg-)?emoji\s*>", re.I)

#: Code points that may open an emoji cluster.
_EMOJI_RANGES: tuple[tuple[int, int], ...] = (
    (0x00A9, 0x00A9),  # ©
    (0x00AE, 0x00AE),  # ®
    (0x203C, 0x203C),  # ‼
    (0x2049, 0x2049),  # ⁉
    (0x2122, 0x2122),  # ™
    (0x2139, 0x2139),  # ℹ
    (0x2190, 0x21AA),  # arrows → ↑ ↔ etc.
    (0x231A, 0x231B),  # ⌚ ⌛
    (0x2328, 0x2328),  # ⌨
    (0x23E9, 0x23FA),  # media controls ⏩ ⏪ ⏸ ⏹ ⏺ ⏳ ⏱ ⏲
    (0x24C2, 0x24C2),  # Ⓜ️
    (0x25AA, 0x25FE),  # geometric shapes ▶ ◀ ▫️ ▰ ▱
    (0x2600, 0x27BF),  # misc symbols & dingbats ⚠ ✦ ➤ ➥ ❌ ✖
    (0x2934, 0x2935),  # ⤴ ⤵
    (0x2B05, 0x2B07),  # ⬅ ➡ ⬆
    (0x2B1B, 0x2B1C),  # ⬛ ⬜
    (0x2B50, 0x2B55),  # ⭐ ⬔
    (0x3030, 0x3030),  # 〰
    (0x303D, 0x303D),  # 〽
    (0x3297, 0x3299),  # ㊗ ㊙
    (0x1F000, 0x1FAFF),  # the pictographic planes
)

#: Variation selectors — a presentation hint, never part of the identity.
_VARIATION_SELECTORS = ("\ufe0e", "\ufe0f")

#: Zero width joiner — glues two code points into a single emoji.
_ZWJ = "\u200d"

#: Skin-tone modifiers (U+1F3FB .. U+1F3FF).
_SKIN_LOW, _SKIN_HIGH = 0x1F3FB, 0x1F3FF

#: Keycap combining enclosing keycap.
_KEYCAP = "\u20e3"

#: The code points that never open an emoji cluster.
_SKIP = frozenset({ord(_ZWJ), *(ord(s) for s in _VARIATION_SELECTORS)})

#: Tag characters used by subdivision flags (U+E0020 .. U+E007F).
_TAG_LOW, _TAG_HIGH = 0xE0020, 0xE007F

#: Regional indicators — two of them make one country flag.
_FLAG_LOW, _FLAG_HIGH = 0x1F1E6, 0x1F1FF

# A mapping cache: {glyph: emoji_id}.  Never mutated in place; replaced whole.
_MAP: dict[str, str] = {}

# The same mappings indexed by their *normalised* glyph, so a mapping
# registered as "⏱" also matches the "⏱️" that the source actually contains.
_NORMALISED: dict[str, str] = {}

# Loaded from the environment at import time (DB values win later).
_CONFIG_MAP: dict[str, str] = {}


def normalise(glyph: str) -> str:
    """Strip the presentation selectors from a glyph.

    ``⏱`` and ``⏱️`` are the same emoji; only the rendering differs.  The
    ZWJ and the skin-tone modifiers are kept because they change the
    meaning of the sequence.
    """
    if not glyph:
        return ""
    for sel in _VARIATION_SELECTORS:
        glyph = glyph.replace(sel, "")
    return glyph


def _is_emoji_start(char: str) -> bool:
    """True when the code point may open an emoji cluster."""
    if not char:
        return False
    cp = ord(char)
    if cp in _SKIP:
        return False
    return any(low <= cp <= high for low, high in _EMOJI_RANGES)


def _keycap_end(text: str, start: int) -> int | None:
    """The index past a keycap sequence, or None when there is none.

    Keycaps are ``<digit>`` + optional ``U+FE0F`` + ``U+20E3``.
    """
    if not text[start].isdigit():
        return None
    rest = text[start + 1 :]
    if rest.startswith("\ufe0f" + _KEYCAP):
        return start + 3
    if rest.startswith(_KEYCAP):
        return start + 2
    return None


def _is_skin_tone(char: str) -> bool:
    return bool(char) and _SKIN_LOW <= ord(char) <= _SKIN_HIGH


def _is_tag(char: str) -> bool:
    return bool(char) and _TAG_LOW <= ord(char) <= _TAG_HIGH


def _is_regional(char: str) -> bool:
    return bool(char) and _FLAG_LOW <= ord(char) <= _FLAG_HIGH


def _cluster_end(text: str, start: int) -> int:
    """The index just past the emoji cluster that starts at ``start``."""
    i = start + 1
    n = len(text)

    # A country flag is two regional indicators.
    if _is_regional(text[start]) and i < n and _is_regional(text[i]):
        return i + 1

    # Keycap sequences: 1️⃣  — base, optional VS16, U+20E3.
    if text[i : i + 1] == _KEYCAP:
        return i + 1

    # Variation selectors and skin-tone modifiers.
    while i < n and (text[i] in _VARIATION_SELECTORS or _is_skin_tone(text[i])):
        i += 1

    # Tag sequences (subdivision flags).
    if i < n and _is_tag(text[i]):
        while i < n and _is_tag(text[i]):
            i += 1
        return i

    # ZWJ sequences: 👨‍👩‍👦.
    while i + 1 < n and text[i] == _ZWJ and _is_emoji_start(text[i + 1]):
        i += 2
        while i < n and (text[i] in _VARIATION_SELECTORS or _is_skin_tone(text[i])):
            i += 1

    return i


def iter_clusters(text: str) -> Iterator[tuple[int, int, str]]:
    """Yield ``(start, end, cluster)`` for every emoji cluster in ``text``.

    The cluster is the *exact* source text, so a wrapper keeps the original
    glyph (including its variation selector) as its fallback.
    """
    if not text:
        return
    i = 0
    n = len(text)
    while i < n:
        keycap = _keycap_end(text, i)
        if keycap is not None:
            yield i, keycap, text[i:keycap]
            i = keycap
        elif _is_emoji_start(text[i]):
            end = _cluster_end(text, i)
            yield i, end, text[i:end]
            i = end
        else:
            i += 1


def _opaque_spans(text: str) -> list[tuple[int, int]]:
    """The spans occupied by an existing custom-emoji wrapper.

    Their content is left completely alone, which is what stops a second
    ``apply()`` from wrapping the fallback emoji a second time.
    """
    spans: list[tuple[int, int]] = []
    for match in _WRAPPED_RE.finditer(text):
        close = _CLOSE_RE.search(text, match.end())
        spans.append((match.start(), close.end() if close else len(text)))
    return spans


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
    raw = os.getenv("PREMIUM_EMOJI", "")
    try:
        import config
        raw = getattr(config, "PREMIUM_EMOJI", "") or raw
    except Exception:  # noqa: BLE001
        pass
    return _parse_env(raw)


def current_map() -> dict[str, str]:
    """The active mapping: {glyph: emoji_id}."""
    return dict(_MAP)


def emoji_id_for(glyph: str) -> str | None:
    """The custom emoji id registered for a glyph (None = use the standard emoji)."""
    if not glyph:
        return None
    found = _MAP.get(glyph)
    if found:
        return found
    return _NORMALISED.get(normalise(glyph))


def _lookup(cluster: str) -> str | None:
    """The custom emoji id for one emoji cluster, if there is one."""
    found = _MAP.get(cluster)
    if found:
        return found
    return _NORMALISED.get(normalise(cluster))


def _apply_segment(text: str) -> str:
    """Wrap every registered emoji cluster inside one plain-text segment."""
    if not text:
        return text
    out: list[str] = []
    last = 0
    for start, end, cluster in iter_clusters(text):
        emoji_id = _lookup(cluster)
        if not emoji_id:
            continue
        out.append(text[last:start])
        out.append(EMOJI_TAG.format(emoji_id=emoji_id, glyph=cluster))
        last = end
    out.append(text[last:])
    return "".join(out)


def apply(text: str) -> str:
    """Wrap every registered glyph in ``<tg-emoji>``.

    Text without a registered glyph is returned unchanged, which is the
    standard-emoji fallback.  Text that already carries a custom-emoji
    wrapper is left alone, so calling ``apply()`` twice is safe.
    """
    if not text or not _MAP:
        return text
    body = str(text)
    spans = _opaque_spans(body)
    if not spans:
        return _apply_segment(body)
    parts: list[str] = []
    last = 0
    for start, end in spans:
        parts.append(_apply_segment(body[last:start]))
        parts.append(body[start:end])
        last = end
    parts.append(_apply_segment(body[last:]))
    return "".join(parts)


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


def button_icon_and_label(text: str) -> tuple[str, str | None]:
    """``(label, icon_id)`` for a button whose *leading* emoji has a mapping.

    Telegram renders a button icon next to the label, so the emoji must be
    removed from the label text — otherwise the button shows the emoji
    twice (icon + glyph).  When the first emoji is not at the start of the
    label, or stripping it would leave an empty label, the label is kept
    and no icon is attached.
    """
    if not text:
        return text, None
    body = str(text)
    clusters = list(iter_clusters(body))
    if not clusters or clusters[0][0] != 0:
        return body, None
    _start, end, cluster = clusters[0]
    emoji_id = _lookup(cluster)
    if not emoji_id:
        return body, None
    remainder = body[end:].lstrip()
    if not remainder:
        return body, None  # the label *is* the emoji — keep it, skip the icon
    return remainder, emoji_id


def button_icon(text: str) -> str | None:
    """The custom emoji id to use as a button icon for a label.

    The first emoji cluster in the label that has a mapping wins; otherwise
    the standard emoji is used by the button itself.
    """
    if not text or not _MAP:
        return None
    for _start, _end, cluster in iter_clusters(str(text)):
        emoji_id = _lookup(cluster)
        if emoji_id:
            return emoji_id
    return None


def set_mapping(mapping: dict[str, str]) -> None:
    """Replace the in-memory mapping (used after loading from the database)."""
    global _MAP, _NORMALISED
    _MAP = {str(k): str(v).strip() for k, v in (mapping or {}).items() if str(v).strip()}
    _NORMALISED = {}
    for glyph, emoji_id in _MAP.items():
        _NORMALISED.setdefault(normalise(glyph), emoji_id)


def merge_mapping(mapping: dict[str, str]) -> None:
    """Merge more mappings into the active one."""
    global _MAP
    merged = dict(_MAP)
    for glyph, emoji_id in (mapping or {}).items():
        if str(emoji_id).strip():
            merged[str(glyph)] = str(emoji_id).strip()
    set_mapping(merged)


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
    set_mapping(remaining)
    return bool(deleted)


async def refresh() -> dict[str, str]:
    """Re-read the mapping from the database."""
    return await load_from_db()


def catalogue_mapping() -> dict[str, str]:
    """The curated custom-emoji catalogue as ``{glyph: emoji_id}``.

    The catalogue is plain data (no Telegram imports), so it can be read
    from a worker, a test or the owner panel alike.
    """
    try:
        from autoanime.services import emoji_catalogue
    except Exception as exc:  # noqa: BLE001
        log.debug("emoji catalogue unavailable: %s", exc)
        return {}
    return emoji_catalogue.ids()


async def seed_catalogue(persist: bool = False, overwrite: bool = False) -> int:
    """Load the curated catalogue into the active mapping.

    With ``persist=True`` the mappings are also written to the database so
    they survive a restart.  Existing rows win unless ``overwrite`` is set —
    the same rule the in-memory merge follows, so an explicit ``/setemoji``
    or ``PREMIUM_EMOJI`` entry is never silently replaced by the catalogue.
    The return value is the number of catalogue mappings that are active
    after the call.
    """
    catalogue = catalogue_mapping()
    if not catalogue:
        return 0
    if persist:
        try:
            from autoanime import db as db_module
            stored = await db_module.db.all_premium_emoji()
        except Exception as exc:  # noqa: BLE001
            log.warning("cannot persist the emoji catalogue: %s", exc)
            stored = {}
        for glyph, emoji_id in catalogue.items():
            if overwrite or glyph not in stored:
                try:
                    await db_module.db.set_premium_emoji(glyph, emoji_id)
                except Exception as exc:  # noqa: BLE001
                    log.warning("cannot persist %s: %s", glyph, exc)
    additions = {
        glyph: emoji_id for glyph, emoji_id in catalogue.items()
        if overwrite or glyph not in _MAP
    }
    merge_mapping(additions)
    return len(catalogue)


def summary() -> str:
    """One-line summary for the owner panel."""
    if not _MAP:
        return "none"
    return " · ".join(f"{g}={v}" for g, v in sorted(_MAP.items())[:12])


__all__ = [
    "EMOJI_TAG", "apply", "button_icon", "button_icon_and_label",
    "catalogue_mapping", "current_map", "emoji_id_for", "iter_clusters",
    "load_from_db", "merge_mapping", "normalise", "refresh", "remove_emoji",
    "seed_catalogue", "set_emoji", "set_mapping", "strip", "summary",
]
