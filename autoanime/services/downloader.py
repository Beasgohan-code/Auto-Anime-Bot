"""Telegram upload helpers (video/document, progress, split, 2 GB limit)."""

from __future__ import annotations

import asyncio
import logging
import queue
import re
import shutil
import subprocess
from pathlib import Path

import config
from autoanime.services.encoder import probe_media

log = logging.getLogger("autoanime.uploader")

VIDEO_EXTS = (".mp4", ".mkv", ".m4v", ".webm", ".mov", ".ts", ".avi")


def split_video(path: str | Path, max_bytes: int) -> list[str]:
    """Split a too-large video into stream-copied parts.

    Validates the ffmpeg exit code, removes stale parts from earlier
    attempts, and rejects empty or oversized parts — the uploader must
    never receive broken files.
    """
    path = Path(path)
    meta = probe_media(path)
    dur = meta.get("duration") or 0
    size = path.stat().st_size
    if dur <= 0 or size <= max_bytes:
        return []
    part_dur = max(60.0, dur * (max_bytes / size) * 0.92)
    out_pattern = path.with_name(path.stem + ".part%03d" + path.suffix)
    # stale parts from previous attempts would pollute the result glob
    for stale in path.parent.glob(path.stem + ".part*" + path.suffix):
        try:
            stale.unlink()
        except OSError:
            pass
    ffmpeg = shutil.which(config.FFMPEG) or config.FFMPEG
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(path),
           "-c", "copy", "-map", "0", "-f", "segment",
           "-segment_time", f"{part_dur:.1f}", "-reset_timestamps", "1", str(out_pattern)]
    proc = subprocess.run(cmd, capture_output=True, timeout=config.ENCODE_TIMEOUT)
    if proc.returncode != 0:
        tail = " | ".join(ln.strip() for ln in (proc.stderr or "").splitlines() if ln.strip()[-3:] if ln.strip()) if proc.stderr else ""
        raise RuntimeError(f"ffmpeg split failed (exit {proc.returncode}): {tail[:300]}")
    prefix = path.stem + ".part"
    parts: list[str] = []
    for part in sorted(path.parent.glob(prefix + "*" + path.suffix)):
        if not part.is_file() or part.stat().st_size == 0:
            raise RuntimeError(f"split produced an empty part: {part.name}")
        if part.stat().st_size > max_bytes:
            raise RuntimeError(f"split part exceeds the upload limit: {part.name} "
                               f"({part.stat().st_size / 1048576:.0f} MB > {max_bytes / 1048576:.0f} MB)")
        parts.append(str(part))
    if not parts:
        raise RuntimeError("ffmpeg split produced no parts")
    return parts


def _auto_thumbnail(video_path: Path, caption: str = "") -> str | None:
    """Generate a 1280x720 poster thumbnail from the video (best effort)."""
    try:
        from autoanime.services.encoder import make_thumbnail
        out = video_path.with_name(video_path.stem + ".thumb.jpg")
        title = ""
        try:
            m = re.search(r"<b>(.*?)</b>", caption or "", re.S)
            if m:
                title = re.sub(r"<[^>]+>", "", m.group(1)).strip()
        except Exception:  # noqa: BLE001
            title = ""
        path = make_thumbnail(video_path, out, title=title or video_path.stem,
                              season="1", episode="1")
        if path and Path(path).exists():
            return str(path)
    except Exception as exc:  # noqa: BLE001
        log.info("auto thumbnail failed for %s: %s", video_path, exc)
    # fallback: a bare poster frame with ffmpeg
    try:
        ffmpeg = shutil.which(config.FFMPEG) or config.FFMPEG
        out = video_path.with_name(video_path.stem + ".thumb.jpg")
        proc = subprocess.run(
            [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
             "-ss", "2", "-i", str(video_path), "-frames:v", "1",
             "-vf", "scale=1280:720:force_original_aspect_ratio=decrease",
             "-q:v", "3", str(out)],
            capture_output=True, timeout=90,
        )
        if proc.returncode == 0 and out.exists() and out.stat().st_size > 500:
            return str(out)
    except Exception as exc:  # noqa: BLE001
        log.info("ffmpeg poster frame failed for %s: %s", video_path, exc)
    return None


async def upload_media(client, chat_id: int, path: str | Path, caption: str = "",
                       reply_markup=None, thumbnail: str | None = None,
                       as_document: bool | None = None, progress_cb=None,
                       disable_notification: bool = False) -> dict:
    """Upload one video/document. Returns {'messages': [Message], 'parts': n}.

    Files larger than MAX_UPLOAD_MB are split into parts and sent as documents.
    progress_cb(percent) is called from the event loop.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(str(path))
    size = path.stat().st_size
    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    ext = path.suffix.lower()

    parts: list[Path] = [path]
    if size > max_bytes and ext in VIDEO_EXTS:
        split = await asyncio.to_thread(split_video, path, max_bytes)
        if split:
            parts = [Path(p) for p in split]
        else:
            raise RuntimeError(f"File is {size / 1048576:.0f} MB — too large for Telegram")

    # Every uploaded video carries a thumbnail.  When the caller did not
    # supply one (e.g. the Original upload or a manga/video job) generate a
    # poster frame with FFmpeg from the video itself.
    if not thumbnail or not Path(thumbnail).exists():
        if ext in (".mp4", ".mkv", ".m4v", ".webm", ".mov"):
            thumbnail = await asyncio.to_thread(
                _auto_thumbnail, path, caption)

    loop = asyncio.get_running_loop()
    messages = []
    total_parts = len(parts)
    for i, part in enumerate(parts, 1):
        part_size = part.stat().st_size
        if part_size <= 0:
            raise RuntimeError(f"Empty part before upload: {part.name}")
        meta = await asyncio.to_thread(probe_media, part)
        part_caption = caption if total_parts == 1 else f"{caption}\n<i>(part {i}/{total_parts})</i>"
        part_caption = (part_caption or "")[:1024]

        def progress(current, total, _i=i):
            if progress_cb:
                try:
                    base = (_i - 1) / total_parts
                    pct = (base + (current / total if total else 0) / total_parts) * 100
                    loop.call_soon_threadsafe(progress_cb, pct)
                except Exception:
                    pass

        part_ext = part.suffix.lower()
        # MKV is always sent as a document (Telegram video uploads accept MP4
        # only); MP4 keeps streaming video when it fits.
        is_mkv = part_ext == ".mkv"
        use_doc = as_document if as_document is not None else (
            is_mkv or part_ext not in VIDEO_EXTS or part_size > max_bytes or total_parts > 1
        )
        thumb = str(thumbnail) if thumbnail and Path(thumbnail).exists() and part_ext in (".mp4", ".mkv", ".m4v") else None

        if use_doc:
            msg = await client.send_document(
                chat_id=chat_id, document=str(part), caption=part_caption,
                thumb=thumb, reply_markup=reply_markup if i == total_parts else None,
                progress=progress if progress_cb else None,
                disable_notification=disable_notification,
            )
        else:
            msg = await client.send_video(
                chat_id=chat_id, video=str(part), caption=part_caption,
                thumb=thumb, duration=int(meta.get("duration") or 0),
                width=int(meta.get("width") or 0), height=int(meta.get("height") or 0),
                supports_streaming=True,
                reply_markup=reply_markup if i == total_parts else None,
                progress=progress if progress_cb else None,
                disable_notification=disable_notification,
            )
        messages.append(msg)
    return {"messages": messages, "parts": total_parts}


def file_id_of(message) -> str | None:
    for attr in ("video", "document", "animation", "audio"):
        media = getattr(message, attr, None)
        if media is not None:
            return getattr(media, "file_id", None)
    return None


async def copy_stored_file(client, chat_id: int, record: dict):
    """Send a stored quality file to a user via copy_message."""
    return await client.copy_message(
        chat_id=chat_id,
        from_chat_id=int(record["chat_id"]),
        message_id=int(record["message_id"]),
    )
