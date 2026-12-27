"""Who is allowed to have their download encoded.

Encoding costs a lot of CPU (five FFmpeg passes), so by default only the
owner gets encoded files.  Everyone else receives the original file that was
downloaded.

Three modes, stored in the ``settings`` table under ``encode_mode``:

``owner``  (default) only the owner's own jobs are encoded; other users
           receive the original file.
``all``    every job is encoded (the old behaviour).
``off``    nothing is encoded; everybody receives the original file.

On top of the mode the owner can request encoding for one specific job
(the "🧩 Encode" button on a delivered file), which is stored on the job as
``job.encode = True``.
"""

from __future__ import annotations

import logging

import config

log = logging.getLogger("autoanime.encoding")

MODE_OWNER = "owner"
MODE_ALL = "all"
MODE_OFF = "off"
MODES = (MODE_OWNER, MODE_ALL, MODE_OFF)

DEFAULT_MODE = MODE_OWNER

# How long a finished job stays available for an owner "encode this" request.
RECENT_JOBS = 40


def _default_mode() -> str:
    """The mode used when nothing is stored yet (``ENCODE_MODE`` in the env)."""
    mode = str(getattr(config, "ENCODE_MODE", "") or "").strip().lower()
    return mode if mode in MODES else DEFAULT_MODE


async def get_mode() -> str:
    """The active encoding mode."""
    try:
        from autoanime import db as db_module
        raw = await db_module.db.get_setting("encode_mode", _default_mode())
    except Exception as exc:  # noqa: BLE001
        log.debug("encode mode unavailable: %s", exc)
        raw = None
    mode = str(raw or _default_mode()).strip().lower()
    return mode if mode in MODES else DEFAULT_MODE


async def set_mode(mode: str) -> str:
    """Store the encoding mode and return the value that was applied."""
    mode = str(mode or "").strip().lower()
    if mode not in MODES:
        mode = DEFAULT_MODE
    from autoanime import db as db_module
    await db_module.db.set_setting("encode_mode", mode)
    return mode


async def cycle_mode() -> str:
    """Switch to the next mode (used by the owner panel button)."""
    current = await get_mode()
    order = list(MODES)
    nxt = order[(order.index(current) + 1) % len(order)]
    return await set_mode(nxt)


def is_owner(user_id: int) -> bool:
    """True when the id belongs to the bot owner."""
    try:
        return int(user_id) == int(config.OWNER_ID or 0) and int(config.OWNER_ID or 0) != 0
    except (TypeError, ValueError):
        return False


def _requested(job) -> bool:
    """True when the job explicitly asks to be encoded."""
    if getattr(job, "encode", None) is True:
        return True
    extra = getattr(job, "extra", None) or {}
    return bool(extra.get("encode_requested"))


async def should_encode(job) -> bool:
    """Whether this job must be encoded.

    ``config.ENCODE_ENABLED`` is the master switch: when it is off nothing is
    encoded, whatever the mode says.
    """
    if not config.ENCODE_ENABLED:
        return False
    mode = await get_mode()
    if mode == MODE_OFF:
        return False
    if _requested(job):
        return True
    if mode == MODE_ALL:
        return True
    return is_owner(getattr(job, "user_id", 0))


async def describe() -> str:
    """One-line description of the current policy (owner panel)."""
    mode = await get_mode()
    if not config.ENCODE_ENABLED:
        return "disabled (ENCODE=False) — everybody gets the original file"
    if mode == MODE_OFF:
        return "off — everybody gets the original file"
    if mode == MODE_ALL:
        return "all — every job is encoded"
    return "owner — only the owner gets encoded files"


__all__ = [
    "DEFAULT_MODE", "MODES", "MODE_ALL", "MODE_OFF", "MODE_OWNER",
    "cycle_mode", "describe", "get_mode", "is_owner", "set_mode", "should_encode",
]
