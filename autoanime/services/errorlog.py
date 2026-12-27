"""Owner DM error reports.

Every unhandled failure — a crashed job, a failed command, a card that
could not even be sent — is formatted into one rich error card and
dropped straight into the owner's DM, so production problems surface
without tailing logs.  Reports are throttled: identical errors are
collapsed and the total rate is capped, so a broken loop cannot flood
the owner's chat.
"""

from __future__ import annotations

import asyncio
import logging
import time
import traceback

import config

log = logging.getLogger("autoanime.errorlog")

#: Collapse identical reports for this long (seconds).
DEDUPE_TTL = 120.0
#: Never send more than this many reports per minute.
RATE_LIMIT = 20

# ---------------------------------------------------------------- scrubbing
# Error cards leave the process — anything credential-shaped in the
# detail/traceback/context is redacted first (audit: sanitize errorlogs).
_BOT_TOKEN_RE = None
_KV_SECRET_RE = None
_LONG_RUN_RE = None


def _compiled():
    global _BOT_TOKEN_RE, _KV_SECRET_RE, _LONG_RUN_RE
    if _BOT_TOKEN_RE is None:
        import re
        _BOT_TOKEN_RE = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}\b")
        _KV_SECRET_RE = re.compile(
            r"\b(BOT_TOKEN|API_HASH|API_ID|DATABASE_URL|SESSION_STRING|SESSION|"
            r"PASSWORD|PASSWD|TOKEN|SECRET|API_KEY|AUTH_TOKEN)\s*[=:]\s*[^\s&'\"<>]+",
            re.IGNORECASE)
        _LONG_RUN_RE = re.compile(
            r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/=_-]{40,}(?![A-Za-z0-9+/=_-])")
    return _BOT_TOKEN_RE, _KV_SECRET_RE, _LONG_RUN_RE


def _scrub(text: str) -> str:
    """Redact credential-shaped substrings from error text/tracebacks."""
    if not text:
        return text
    bot_re, kv_re, run_re = _compiled()
    text = bot_re.sub("[redacted-token]", text)
    text = kv_re.sub(lambda m: f"{m.group(1)}=[redacted]", text)
    text = run_re.sub("[redacted]", text)
    return text


_recent: dict[str, float] = {}
_window: list[float] = []
_lock = asyncio.Lock()
_reporting = False


def _signature(title: str, detail: str) -> str:
    return f"{title}|{detail[:220]}"


def _card(title: str, detail: str, *, context: dict | None = None,
          trace: str = "") -> str:
    from autoanime.ui import cards
    from autoanime.utils.formatting import escape

    rows = []
    for k, v in (context or {}).items():
        if v not in (None, "", "None"):
            rows.append((str(k), _scrub(str(v))))
    body = (
        f"<p><mark>{escape(title)}</mark></p>"
        f"<blockquote expandable>{escape(detail[:900])}</blockquote>"
    )
    if rows:
        body += cards.rich_kv_table(rows)
    if trace:
        body += (
            "<details><summary><b>📄 Traceback</b></summary>"
            f"<pre>{escape(trace[-1200:])}</pre></details>"
        )
    return cards.shell("🚨 Owner alert", body,
                       f"{config.BOT_NAME} v{config.VERSION}")


def _format_detail(detail) -> tuple[str, str]:
    """``(text, trace)`` for an exception or a plain value."""
    if isinstance(detail, BaseException):
        trace = "".join(traceback.format_exception(
            type(detail), detail, detail.__traceback__))
        return _scrub(f"{type(detail).__name__}: {detail}"), _scrub(trace)
    return _scrub(str(detail or "")), ""


async def report_error(title: str, detail, *, context: dict | None = None,
                       chat_id=None) -> None:
    """Send an error card to the owner's DM (never raises).

    ``detail`` may be an exception — its type and message are used and a
    collapsible traceback is attached.  Reports whose chat is the owner's
    own chat are skipped: the failure card is already in front of them.
    """
    if not config.OWNER_ID or not config.OWNER_ERROR_REPORTS:
        return
    detail, trace = _format_detail(detail)

    try:
        if chat_id is not None and int(chat_id) == int(config.OWNER_ID):
            return
    except (TypeError, ValueError):
        pass

    sig = _signature(title, detail)
    async with _lock:
        now = time.monotonic()
        if now - _recent.get(sig, 0.0) < DEDUPE_TTL:
            return
        while _window and now - _window[0] > 60.0:
            _window.pop(0)
        if len(_window) >= RATE_LIMIT:
            return
        _recent[sig] = now
        _window.append(now)
        while len(_recent) > 200:
            _recent.pop(next(iter(_recent)))

    global _reporting
    if _reporting:
        return                      # never let a report trigger itself
    _reporting = True
    try:
        from autoanime.services.jobs import manager
        from autoanime.ui.send import send_card
        await send_card(manager.client, config.OWNER_ID,
                        _card(title, detail, context=context, trace=trace))
    except Exception as exc:  # noqa: BLE001
        log.debug("owner error report failed: %s", exc)
    finally:
        _reporting = False


def report_error_sync(title: str, detail, **kw) -> None:
    """Fire-and-forget variant for contexts that may or may not have a loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(report_error(title, detail, **kw))
        return
    loop.create_task(report_error(title, detail, **kw))


__all__ = ["report_error", "report_error_sync"]
