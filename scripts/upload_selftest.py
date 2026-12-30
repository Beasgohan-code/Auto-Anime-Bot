#!/usr/bin/env python3
"""Offline upload pipeline self-test (no Telegram token required).

Exercises ``upload_media`` against a mock Telegram client:
  1. MP4 -> send_video with thumbnail
  2. MKV -> send_document with thumbnail and .mkv filename
  3. missing thumbnail -> auto-generated and attached
  4. file above MAX_UPLOAD_MB -> split parts sent as documents

Run: python3 scripts/upload_selftest.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from autoanime.services import downloader  # noqa: E402


class MockClient:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    async def send_video(self, **kw):
        self.calls.append(("video", kw))
        return object()

    async def send_document(self, **kw):
        self.calls.append(("document", kw))
        return object()


def _fake_probe(_path):
    return {"duration": 12, "width": 1280, "height": 720}


async def main() -> int:
    failures = []
    downloader.probe_media = _fake_probe
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        thumb = tmp / "thumb.jpg"
        thumb.write_bytes(b"thumb")
        mp4 = tmp / "episode.mp4"
        mp4.write_bytes(b"0" * 4096)
        mkv = tmp / "episode.mkv"
        mkv.write_bytes(b"0" * 4096)

        # 1. MP4 video + thumbnail
        c = MockClient()
        await downloader.upload_media(c, 1, mp4, "cap", thumbnail=str(thumb))
        ok = c.calls and c.calls[0][0] == "video" and c.calls[0][1].get("thumb") == str(thumb)
        print(("PASS" if ok else "FAIL"), "MP4 sent as video with thumbnail")
        if not ok:
            failures.append("mp4")

        # 2. MKV document + thumbnail
        c = MockClient()
        await downloader.upload_media(c, 1, mkv, "cap", thumbnail=str(thumb))
        ok = c.calls and c.calls[0][0] == "document" and c.calls[0][1].get("thumb") == str(thumb)
        print(("PASS" if ok else "FAIL"), "MKV sent as document with thumbnail")
        if not ok:
            failures.append("mkv")

        # 3. Auto thumbnail when none supplied
        c = MockClient()
        orig_auto = downloader._auto_thumbnail
        downloader._auto_thumbnail = lambda p, cap="": str(thumb)
        try:
            await downloader.upload_media(c, 1, mp4, "cap")
        finally:
            downloader._auto_thumbnail = orig_auto
        ok = c.calls and c.calls[0][1].get("thumb") == str(thumb)
        print(("PASS" if ok else "FAIL"), "missing thumbnail auto-generated")
        if not ok:
            failures.append("auto-thumb")

        # 4. >limit split path
        big = tmp / "big.mp4"
        big.write_bytes(b"0" * 4096)
        part1 = tmp / "big.part1.mp4"
        part2 = tmp / "big.part2.mp4"
        part1.write_bytes(b"1" * 1024)
        part2.write_bytes(b"2" * 1024)
        old_mb, old_split = config.MAX_UPLOAD_MB, downloader.split_video
        config.MAX_UPLOAD_MB = 0.000001
        downloader.split_video = lambda p, mb: [str(part1), str(part2)]
        c = MockClient()
        try:
            res = await downloader.upload_media(c, 1, big, "cap", thumbnail=str(thumb))
        finally:
            config.MAX_UPLOAD_MB = old_mb
            downloader.split_video = old_split
        ok = res.get("parts") == 2 and len(c.calls) == 2 and all(
            kind == "document" for kind, _ in c.calls)
        print(("PASS" if ok else "FAIL"), "oversize file split into document parts")
        if not ok:
            failures.append("split")

    print("upload selftest:", "OK" if not failures else f"FAILED {failures}")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
