"""Service start/stop notices for the configured log channel.

The bot posts a short line to ``SERVICE_LOG_CHANNEL`` (falling back to
``LOG_CHANNEL``) whenever the service starts, stops or is restarted, so the
operator can see restarts without reading the host's log files.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import config

log = logging.getLogger("autoanime.service_log")


def service_log_channel() -> int:
    """The chat id that receives service notices (0 = disabled)."""
    return int(getattr(config, "SERVICE_LOG_CHANNEL", 0) or config.LOG_CHANNEL or 0)


async def notify_service_log(client, text: str, *, title: str = "Service log") -> bool:
    """Send one service notice to the configured channel.

    Never raises: a failed notice must not take the bot down.
    """
    channel = service_log_channel()
    if not client or not channel:
        log.info("%s: %s", title, text)
        return False
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    body = f"<b>{title}</b>\n<pre>{text}</pre>\n<i>{stamp}</i>"
    try:
        from autoanime.ui.send import send_card
        await send_card(client, channel, body)
    except Exception as exc:  # noqa: BLE001
        log.warning("service log to %s failed: %s", channel, exc)
        return False
    log.info("%s: %s", title, text)
    return True


async def notify_start(client, detail: str = "") -> bool:
    """Log that the service started."""
    return await notify_service_log(client, detail or "Service started.", title="🟢 Service started")


async def notify_stop(client, detail: str = "") -> bool:
    """Log that the service stopped."""
    return await notify_service_log(client, detail or "Service stopped.", title="🔴 Service stopped")


async def notify_restart(client, detail: str = "") -> bool:
    """Log that the service is restarting."""
    return await notify_service_log(client, detail or "Service restarting.", title="🔄 Service restarting")


__all__ = [
    "notify_restart", "notify_service_log", "notify_start", "notify_stop",
    "service_log_channel",
]
