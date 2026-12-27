"""Upload split path validation (audit Phase 1 — upload reliability).

``split_video`` must check the ffmpeg exit code, drop stale parts from
earlier attempts, and reject empty or oversized parts instead of handing
broken files to the uploader.
"""
from pathlib import Path

import pytest

import autoanime.services.downloader as dl


class FakeResult:
    def __init__(self, returncode=0, stderr="", stdout=""):
        self.returncode = returncode
        self.stderr = stderr
        self.stdout = stdout


@pytest.fixture
def big_file(tmp_path):
    f = tmp_path / "movie.mp4"
    f.write_bytes(b"\0" * 4096)
    return f


@pytest.fixture(autouse=True)
def patch_probe(monkeypatch, big_file):
    monkeypatch.setattr(dl, "probe_media", lambda p: {"duration": 100.0, "width": 1920, "height": 1080})


def test_split_checks_ffmpeg_exit_code(monkeypatch, tmp_path, big_file):
    def fake_run(cmd, **kw):
        return FakeResult(returncode=1, stderr="broken stream")

    monkeypatch.setattr(dl.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(dl.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="split failed"):
        dl.split_video(big_file, max_bytes=1024)


def test_split_removes_stale_parts(monkeypatch, tmp_path, big_file):
    stale = tmp_path / "movie.part000.mp4"
    stale.write_bytes(b"old garbage")
    fresh = tmp_path / "movie.part000.mp4"  # same name: fake run recreates it

    def fake_run(cmd, **kw):
        stale.write_bytes(b"new content")  # ffmpeg recreates the part
        return FakeResult(returncode=0)

    monkeypatch.setattr(dl.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(dl.subprocess, "run", fake_run)
    parts = dl.split_video(big_file, max_bytes=1024)
    assert len(parts) == 1
    assert Path(parts[0]).read_bytes() == b"new content", "stale part must not survive"


def test_split_rejects_empty_part(monkeypatch, tmp_path, big_file):
    def fake_run(cmd, **kw):
        (tmp_path / "movie.part000.mp4").write_bytes(b"")
        (tmp_path / "movie.part001.mp4").write_bytes(b"data")
        return FakeResult(returncode=0)

    monkeypatch.setattr(dl.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(dl.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="empty"):
        dl.split_video(big_file, max_bytes=1024)


def test_split_rejects_oversized_part(monkeypatch, tmp_path, big_file):
    def fake_run(cmd, **kw):
        (tmp_path / "movie.part000.mp4").write_bytes(b"x" * 4096)  # > max_bytes
        return FakeResult(returncode=0)

    monkeypatch.setattr(dl.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(dl.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="exceeds"):
        dl.split_video(big_file, max_bytes=1024)


def test_split_skips_small_files(tmp_path, big_file):
    # size <= max_bytes and probe ok → no split needed, no ffmpeg call
    assert dl.split_video(big_file, max_bytes=10 * 1024 * 1024) == []


def test_split_reports_zero_parts(monkeypatch, tmp_path, big_file):
    def fake_run(cmd, **kw):
        return FakeResult(returncode=0)

    monkeypatch.setattr(dl.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(dl.subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="no parts"):
        dl.split_video(big_file, max_bytes=1024)


def test_upload_media_rejects_empty_part_file(tmp_path, monkeypatch):
    """Each part must be re-validated right before upload."""
    empty = tmp_path / "part.mp4"
    empty.write_bytes(b"")
    sent = []

    class FakeClient:
        async def send_document(self, **kw):
            sent.append(kw)

            class Msg:
                document = object()
                message_id = 1
                chat = type("C", (), {"id": 1})()

            return Msg()

    monkeypatch.setattr(dl, "probe_media", lambda p: {"duration": 1.0})
    with pytest.raises(RuntimeError, match="Empty"):
        import asyncio
        asyncio.run(dl.upload_media(FakeClient(), 1, empty))
    assert not sent
