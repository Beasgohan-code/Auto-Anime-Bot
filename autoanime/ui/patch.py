"""Apply the premium-emoji mapping to *every* outbound message.

``ui.send`` already wraps the rich card path, but the raw client calls —
channel uploads, poster sends, document captions, plain notifications —
bypassed it, so those messages kept their standard emoji.  This patch
hooks the client methods themselves, so no send can skip the mapping.

``emoji.apply`` is idempotent (already-wrapped glyphs are left alone),
which makes a second application through both layers harmless.

``Message.reply`` / ``Message.edit_text`` route through ``Client`` too,
so patching the client covers those call sites as well.
"""

from __future__ import annotations

import logging

log = logging.getLogger("autoanime.patch")

#: client method -> (text/caption parameter, its positional index incl. self)
#: indexes verified against kurigram 2.2.x — send_document carries a thumb
#: before the caption, and send_media_group has no caption parameter at all
#: (its captions live in the media list, which is left untouched).
PATCHED: dict[str, tuple[str, int]] = {
    "send_message": ("text", 2),
    "send_photo": ("caption", 3),
    "send_video": ("caption", 3),
    "send_document": ("caption", 4),
    "send_audio": ("caption", 3),
    "send_animation": ("caption", 3),
    "send_cached_media": ("caption", 3),
    "edit_message_text": ("text", 3),
    "edit_message_caption": ("caption", 3),
}

_INSTALLED = False


def _transform(method: str, args: tuple, kwargs: dict) -> tuple[tuple, dict]:
    """Rewrite the text/caption of one client call with the emoji mapping.

    The value may arrive positionally or as a keyword argument; both are
    handled.  Empty values are left untouched.
    """
    spec = PATCHED.get(method)
    if not spec:
        return args, kwargs
    param, index = spec
    from autoanime.services import emoji as emoji_service

    value = kwargs.get(param)
    if value is not None:
        kwargs = dict(kwargs)
        if value:
            kwargs[param] = emoji_service.apply(str(value))
        return args, kwargs
    if len(args) > index and args[index]:
        args = list(args)
        args[index] = emoji_service.apply(str(args[index]))
        args = tuple(args)
    return args, kwargs


def install() -> bool:
    """Patch the client methods in place.  Returns True when installed."""
    global _INSTALLED
    if _INSTALLED:
        return True
    try:
        from wzgram import Client
    except Exception as exc:  # noqa: BLE001
        log.debug("premium-emoji client patch unavailable: %s", exc)
        return False

    for name in PATCHED:
        original = getattr(Client, name, None)
        if original is None or getattr(original, "_premium_wrapped", False):
            continue

        async def wrapper(*args, __orig=original, __name=name, **kwargs):
            args, kwargs = _transform(__name, args, kwargs)
            return await __orig(*args, **kwargs)

        wrapper.__name__ = getattr(original, "__name__", name)
        wrapper.__doc__ = original.__doc__
        wrapper._premium_wrapped = True  # type: ignore[attr-defined]
        setattr(Client, name, wrapper)
    _INSTALLED = True
    log.info("premium-emoji client patch installed (%d methods)", len(PATCHED))
    return True


__all__ = ["PATCHED", "install", "_transform"]
