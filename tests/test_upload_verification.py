"""Upload verification + publishing consistency (audit Phase 2).

A quality may only be marked available when BOTH the Telegram upload
response is valid AND the storage row was persisted. Completion state
must reflect only the qualities that really landed.
"""
import asyncio

import pytest

from autoanime.services import jobs as jobs_mod
from autoanime.services.jobs import Job, JobManager, _check_disk, _verify_upload_response


class Msg:
    def __init__(self, mid, file_id="FILE123"):
        self.id = mid
        self.video = type("V", (), {"file_id": file_id})()
        self.chat = type("C", (), {"id": 5})()


def _run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------- verify response
def test_verify_rejects_none():
    with pytest.raises(ValueError):
        _verify_upload_response(None)


def test_verify_rejects_missing_id():
    with pytest.raises(ValueError, match="no message id"):
        _verify_upload_response(object())


def test_verify_rejects_zero_id():
    with pytest.raises(ValueError, match="no message id"):
        _verify_upload_response(Msg(0))


def test_verify_returns_id_and_file_id():
    mid, fid = _verify_upload_response(Msg(42, "ABC"))
    assert mid == 42 and fid == "ABC"


# --------------------------------------------------------------- register upload
def _quality_profile_like(label="1080p", key="1080p"):
    class P:
        pass
    p = P()
    p.label = label
    p.key = key
    return p


def test_register_upload_happy_path(monkeypatch):
    saved = []
    import autoanime.db as db_mod

    async def ok_save(*a, **kw):
        saved.append(a)

    monkeypatch.setattr(db_mod.db, "save_file", ok_save)

    async def scenario():
        mgr = JobManager()
        job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-u")
        row = await mgr._register_upload(job, "ep-key", _quality_profile_like(),
                                         {"size": 1234}, Msg(77), "bot", 5)
        assert row["ok"] is True and row["via"] == "bot"
        assert saved and saved[0][2] == 5 and saved[0][3] == 77

    _run(scenario())


def test_register_upload_rejects_bad_response(monkeypatch):
    import autoanime.db as db_mod

    saved = []

    async def ok_save(*a, **kw):
        saved.append(a)

    monkeypatch.setattr(db_mod.db, "save_file", ok_save)

    async def scenario():
        mgr = JobManager()
        job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-u")
        row = await mgr._register_upload(job, "ep-key", _quality_profile_like(),
                                         {"size": 1234}, None, "bot", 5)
        assert row["ok"] is False
        assert not saved, "no storage row without a verified response"

    _run(scenario())


def test_register_upload_storage_failure_not_available(monkeypatch):
    import autoanime.db as db_mod

    async def boom(*a, **kw):
        raise RuntimeError("db down")

    monkeypatch.setattr(db_mod.db, "save_file", boom)

    async def scenario():
        mgr = JobManager()
        job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-u")
        row = await mgr._register_upload(job, "ep-key", _quality_profile_like(),
                                         {"size": 1234}, Msg(77), "bot", 5)
        assert row["ok"] is False
        assert "indexed" in row["error"]
        assert mgr.stats["persist_errors"] == 1

    _run(scenario())


# --------------------------------------------------------------- completion keys
def test_uploaded_quality_keys_only_counts_ok_rows():
    rows = [
        {"label": "1080p", "key": "1080", "ok": True, "size": 1},
        {"label": "720p", "key": "720", "ok": False, "error": "x"},
        {"label": "480p", "key": "480", "ok": True, "size": 1},
        {"label": "Original", "ok": True, "size": 1},  # og row has no key
    ]
    assert jobs_mod._uploaded_quality_keys(rows) == ["1080", "480"]


# --------------------------------------------------------------- disk guard
def test_check_disk_raises_when_low(monkeypatch, tmp_path):
    import shutil as sh

    class U:
        free = 10 * 1024 * 1024  # 10 MB

    monkeypatch.setattr(sh, "disk_usage", lambda p: U())
    with pytest.raises(RuntimeError, match="disk"):
        _check_disk(tmp_path, min_mb=512)


def test_check_disk_passes_when_ok(monkeypatch, tmp_path):
    import shutil as sh

    class U:
        free = 2 * 1024 * 1024 * 1024

    monkeypatch.setattr(sh, "disk_usage", lambda p: U())
    _check_disk(tmp_path, min_mb=512)  # must not raise


def test_check_disk_tolerant_of_errors(monkeypatch, tmp_path):
    import shutil as sh

    def boom(p):
        raise OSError("no stat")

    monkeypatch.setattr(sh, "disk_usage", boom)
    _check_disk(tmp_path)  # must not raise


# --------------------------------------------------------------- progress rows
def test_progress_html_shows_job_id_and_eta():
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", episode="3", id="job-id7")
    html = JobManager._progress_html(job, "Downloading", 50.0, [], None, elapsed=20.0)
    assert "job-id7" in html, "job id must be visible on the progress card"
    assert "ETA" in html, "ETA shown when a reliable estimate is possible"


def test_progress_html_hides_eta_at_edges():
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-e")
    html = JobManager._progress_html(job, "Downloading", 100.0, [], None, elapsed=20.0)
    assert "ETA" not in html
    html2 = JobManager._progress_html(job, "Downloading", 2.0, [], None, elapsed=1.0)
    assert "ETA" not in html2, "unreliable estimate must not be shown"


def test_progress_html_shows_warnings():
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-w")
    job.extra["warnings"] = ["720p encode failed — kept other qualities"]
    html = JobManager._progress_html(job, "Uploading", 40.0, [], None)
    assert "720p encode failed" in html
