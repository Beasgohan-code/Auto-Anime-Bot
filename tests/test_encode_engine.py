"""LIVE ENCODE ENGINE panel (owner-specified UI) + parallel encodes.

The encode phase gets the owner's mock made real: a per-quality live
table (Enc/Up stages, speed, speedup, bytes, ETA), done/failed rows
with sizes, a SYSTEM strip (CPU/RAM) and a braille spinner — rendered
with richgram markup.  Encodes run up to ENCODE_CONCURRENCY in
parallel; failures stay isolated per quality.
"""
import asyncio
import time
from pathlib import Path

import pytest


class Msg:
    def __init__(self, mid, fid="F"):
        self.id = mid
        self.video = type("V", (), {"file_id": fid})()
        self.chat = type("C", (), {"id": 5})()

from autoanime.ui import cards
from autoanime.utils import formatting


def _run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ helpers
def test_fmt_elapsed_matches_the_mock():
    assert formatting.fmt_elapsed(202) == "3m 22s"
    assert formatting.fmt_elapsed(42) == "42s"
    assert formatting.fmt_elapsed(3725) == "1h 02m"


def test_fmt_eta_matches_the_mock():
    assert formatting.fmt_eta(568) == "9m 28s"
    assert formatting.fmt_eta(44) == "44s"
    assert formatting.fmt_eta(None) == "—"


def test_engine_bar_partial_blocks():
    bar = formatting.engine_bar(47.0, 10)
    assert bar.count("█") == 4 and bar.count("▒") == 1 and bar.count("░") == 5
    assert formatting.engine_bar(100.0, 10).count("█") == 10
    assert formatting.engine_bar(0.0, 10).count("░") == 10


def test_subscript_quality_label():
    assert formatting.sub_p("480p") == "480ᴘ"
    assert formatting.sub_p("1080p") == "1080ᴘ"
    assert formatting.sub_p("HDRip") == "HDRip"
    assert formatting.sub_p("720p60") == "720p60"


# ------------------------------------------------------------------ card
def _row_running(label="480ᴘ", **kw):
    row = {"stage": "Enc", "label": label, "percent": 43.0,
           "speed": "71.27 KB/s", "speedup": "3.03x",
           "bytes_done": int(30.0 * 1024 * 1024), "bytes_total": int(69.54 * 1024 * 1024),
           "eta": "9m 28s"}
    row.update(kw)
    return row


def test_engine_card_renders_every_mock_element():
    html = cards.encode_engine_card(
        title="[SubsPlease] Dragon Ball Super - 05 [1080p].mkv",
        task_id="46", elapsed=202.0, done=1, total=4, overall=47.0,
        enc_active=3, up_active=1,
        rows=[_row_running(),
              {"stage": "done", "label": "HDRip", "size": int(895.87 * 1024 * 1024)}],
        system={"cpu_percent": 86.0, "mem_percent": 33.6,
                "mem_used_gb": 10.5, "mem_total_gb": 31.3},
        tick=2, done_word="Uploaded")
    assert "LIVE ENCODE ENGINE" in html
    assert "⠹" in html, "braille spinner by tick"
    assert "Task <b>#46</b>" in html and "3m 22s" in html and "Done <b>1/4</b>" in html
    assert "Parallel 3×Enc" in html and "1×Up" in html
    assert "480ᴘ" in html and "43%" in html
    assert "71.27 KB/s" in html and "3.03x" in html
    assert "30.00 MB/~69.54 MB" in html and "ETA 9m 28s" in html
    assert "Uploaded" in html and "895.87 MB" in html
    assert "SYSTEM" in html and "CPU" in html and "86.0%" in html
    assert "RAM" in html and "33.6%" in html and "10.5/31.3 GB" in html
    assert "🔥 PEAK" in html, "86% CPU is peak load"
    assert "<table" in html, "richgram markup, not a mono box"


def test_engine_card_failed_row_and_no_peak_below_85():
    html = cards.encode_engine_card(
        title="x", task_id="9", elapsed=10.0, done=0, total=2, overall=20.0,
        enc_active=2, up_active=0,
        rows=[{"stage": "failed", "label": "720ᴘ", "error": "encode crashed"},
              _row_running(label="1080ᴘ", percent=40.0)],
        system={"cpu_percent": 40.0, "mem_percent": 20.0,
                "mem_used_gb": 2.0, "mem_total_gb": 8.0},
        tick=0)
    assert "720ᴘ" in html and "encode crashed" in html
    assert "🔥" not in html and "●○○" in html, "40% CPU is not peak"
    assert "⠋" in html, "tick 0 -> first spinner frame"


def test_engine_card_without_psutil_data_still_renders():
    html = cards.encode_engine_card(
        title="x", task_id="1", elapsed=5.0, done=0, total=1, overall=10.0,
        enc_active=1, up_active=0, rows=[_row_running()], system=None, tick=1)
    assert "SYSTEM" in html and "n/a" in html


# ------------------------------------------------------------------ parallel encodes
class FakeProfile:
    def __init__(self, key, label):
        self.key = key
        self.label = label
        self.ext = "mkv"


class FakePanel:
    def __init__(self):
        self.updates = []

    async def start(self):
        return None

    async def update(self, html, **kw):
        self.updates.append(html)

    async def finish(self, *a, **kw):
        return None


@pytest.fixture
def fake_encoder(monkeypatch):
    """encode_video fake: 0.25s per quality, reports progress, records
    start/stop times to prove parallelism."""
    from autoanime.services import jobs as jobs_mod
    spans = {}

    def fake_encode(input_path, output_path, profile, *, title=None,
                    duration=None, progress_cb=None, job_id=None, **kw):
        spans[profile.key] = [time.monotonic(), None]
        for pct in (25, 60, 90):
            time.sleep(0.05)
            progress_cb(float(pct), "2.00x")
        time.sleep(0.05)
        out = output_path
        out.write_bytes(b"x" * 1024)
        spans[profile.key][1] = time.monotonic()
        return {"ok": True, "path": str(out), "size": 1024}

    monkeypatch.setattr(jobs_mod, "encode_video", fake_encode)
    monkeypatch.setattr(jobs_mod, "probe_media", lambda *a, **k: {"duration": 60.0})
    monkeypatch.setattr(jobs_mod.config, "ENCODE_CONCURRENCY", 3)
    return spans


def _mgr_for_encode(monkeypatch, tmp_path):
    from autoanime.services import jobs as jobs_mod
    import autoanime.db as db_mod

    class DB:
        def __getattr__(self, name):
            async def noop(*a, **kw):
                return None
            return noop

    monkeypatch.setattr(db_mod, "db", DB())
    mgr = jobs_mod.JobManager()
    mgr.attach(object())
    return mgr


def test_parallel_encodes_overlap_and_render_per_quality(tmp_path, fake_encoder, monkeypatch):
    from autoanime.services import jobs as jobs_mod
    mgr = _mgr_for_encode(monkeypatch, tmp_path)
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="pe1")
    profiles = [FakeProfile("480p", "480p"), FakeProfile("720p", "720p"),
                FakeProfile("1080p", "1080p")]
    panel = FakePanel()
    src = tmp_path / "src.mkv"
    src.write_bytes(b"video")

    async def should_encode(job):
        return True

    encoded = _run(mgr._encode_qualities(job, str(src), tmp_path, 60.0,
                                         profiles, True, panel))
    assert [e["profile"].key for e in encoded] == ["480p", "720p", "1080p"]
    assert all(e["ok"] for e in encoded)
    # parallel: the three spans overlap in time (serial would be 3x longer)
    starts = sorted(v[0] for v in fake_encoder.values())
    ends = sorted(v[1] for v in fake_encoder.values())
    assert starts[2] < ends[0], \
        "overlap: the last encode must START before the first one finishes"
    # the panel saw the engine card with all three quality rows
    assert panel.updates
    last = panel.updates[-1]
    assert "LIVE ENCODE ENGINE" in last
    for label in ("480ᴘ", "720ᴘ", "1080ᴘ"):
        assert label in last


def test_encode_failure_isolated_under_parallelism(tmp_path, fake_encoder, monkeypatch):
    from autoanime.services import jobs as jobs_mod
    mgr = _mgr_for_encode(monkeypatch, tmp_path)
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="pe2")
    profiles = [FakeProfile("480p", "480p"), FakeProfile("720p", "720p")]

    real = jobs_mod.encode_video

    def failing(input_path, output_path, profile, **kw):
        if profile.key == "480p":
            return {"ok": False, "error": "boom"}
        return real(input_path, output_path, profile, **kw)

    monkeypatch.setattr(jobs_mod, "encode_video", failing)
    panel = FakePanel()
    src = tmp_path / "src.mkv"
    src.write_bytes(b"video")
    encoded = _run(mgr._encode_qualities(job, str(src), tmp_path, 60.0,
                                         profiles, True, panel))
    assert encoded[0]["ok"] is False and "boom" in encoded[0]["error"]
    assert encoded[1]["ok"] is True, "one failing quality must not kill the others"
    assert any("480p" in w for w in (job.extra.get("warnings") or []))


# ------------------------------------------------------------------ upload phase
def test_upload_engine_html_zero_good_files_is_safe():
    from autoanime.services import jobs as jobs_mod
    mgr = jobs_mod.JobManager()
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="u2")
    html = mgr._upload_engine_html(job, [], {}, {}, 0)
    assert "LIVE ENCODE ENGINE" in html


# ------------------------------------------------------------------ parallel uploads
class PathedProfile(FakeProfile):
    pass


def _mgr_for_uploads(monkeypatch):
    from autoanime.services import jobs as jobs_mod
    return jobs_mod


def _setup_upload_fakes(monkeypatch, spans, events, *, session=False,
                        fail_paths=(), session_fail_paths=()):
    from autoanime.services import jobs as jobs_mod
    import autoanime.db as db_mod
    from autoanime.services import user_session as us_mod

    class DB:
        def __getattr__(self, name):
            async def noop(*a, **kw):
                return None
            return noop

    async def fake_save(ep_key, q_idx, chat, mid, fid, size):
        events.append(("intent", str(q_idx)))

    monkeypatch.setattr(db_mod, "db", DB())
    monkeypatch.setattr(db_mod.db, "save_file", fake_save)
    monkeypatch.setattr(jobs_mod.config, "MAX_UPLOAD_MB", 20000)

    mids = {"480p": 101, "720p": 102, "1080p": 103}

    async def fake_upload_media(client, chat_id, path, caption="", **kw):
        key = Path(path).stem.removeprefix("up_")
        events.append(("upload-start", key))
        if path in fail_paths:
            raise RuntimeError("upload exploded")
        spans.setdefault(key, [time.monotonic(), None])
        await asyncio.sleep(0.15)
        spans[key][1] = time.monotonic()
        return {"messages": [Msg(mids[key], f"FID-{key}")]}

    monkeypatch.setattr(jobs_mod, "upload_media", fake_upload_media)

    async def fake_configured():
        return session

    async def fake_session_upload(chat, path, caption, thumb=None):
        key = Path(path).stem.removeprefix("up_")
        if path in session_fail_paths:
            raise RuntimeError("session dead")
        events.append(("upload-start", f"session:{key}"))
        await asyncio.sleep(0.15)
        return Msg(mids[key], f"FID-{key}")

    monkeypatch.setattr(us_mod, "configured", fake_configured)
    monkeypatch.setattr(us_mod, "upload_as_user", fake_session_upload)
    return mids


def _upload_scenario(monkeypatch, tmp_path, encoded, panel, use_session=False):
    from autoanime.services import jobs as jobs_mod
    mgr = jobs_mod.JobManager()
    mgr.attach(object())
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="pu1")
    registered = []

    async def fake_register(job_, ep_key, prof, e, msg, via, store_chat):
        registered.append((prof.key, via, msg.id))
        return {"label": prof.label, "key": prof.key, "ok": True,
                "size": e.get("size") or 0}

    monkeypatch.setattr(mgr, "_register_upload", fake_register)
    file_rows = []
    available, count, up_done = _run(mgr._upload_qualities(
        job, "ep1", encoded, None, 55, use_session, panel, file_rows))
    return mgr, job, registered, file_rows, available, count, up_done


def test_parallel_uploads_overlap_register_in_order(tmp_path, monkeypatch):
    from autoanime.services import jobs as jobs_mod
    monkeypatch.setattr(jobs_mod.config, "UPLOAD_CONCURRENCY", 3)
    spans, events = {}, []
    _setup_upload_fakes(monkeypatch, spans, events)
    profiles = [FakeProfile("480p", "480p"), FakeProfile("720p", "720p"),
                FakeProfile("1080p", "1080p")]
    encoded = [{"profile": p, "ok": True, "size": 1000 + i,
                "path": f"/tmp/up_{p.key}.mkv"} for i, p in enumerate(profiles)]
    panel = FakePanel()
    (mgr, job, registered, file_rows, available, count, up_done) = \
        _upload_scenario(monkeypatch, tmp_path, encoded, panel)
    assert count == 3
    from autoanime.services.encoder import quality_index
    assert sorted(available) == sorted(quality_index(p.key) for p in profiles)
    assert [r[0] for r in registered] == ["480p", "720p", "1080p"], \
        "results assemble in profile order despite parallel uploads"
    assert up_done == {"480p": 1000, "720p": 1001, "1080p": 1002}
    starts = sorted(v[0] for v in spans.values())
    ends = sorted(v[1] for v in spans.values())
    assert starts[2] < ends[0], "3 uploads must overlap (concurrency 3)"
    # every durable intent row was written BEFORE its upload started
    from autoanime.services.encoder import quality_index
    for key in ("480p", "720p", "1080p"):
        assert events.index(("intent", str(quality_index(key)))) \
            < events.index(("upload-start", key))
    assert panel.updates and "LIVE ENCODE ENGINE" in panel.updates[-1]


def test_upload_failure_isolated_in_parallel(tmp_path, monkeypatch):
    from autoanime.services import jobs as jobs_mod
    monkeypatch.setattr(jobs_mod.config, "UPLOAD_CONCURRENCY", 2)
    spans, events = {}, []
    _setup_upload_fakes(monkeypatch, spans, events,
                        fail_paths=("/tmp/up_480p.mkv",))
    profiles = [FakeProfile("480p", "480p"), FakeProfile("720p", "720p")]
    encoded = [{"profile": p, "ok": True, "size": 1000 + i,
                "path": f"/tmp/up_{p.key}.mkv"} for i, p in enumerate(profiles)]
    (mgr, job, registered, file_rows, available, count, up_done) = \
        _upload_scenario(monkeypatch, tmp_path, encoded, FakePanel())
    assert count == 1
    assert registered[0][0] == "720p"
    failed = [r for r in file_rows if not r.get("ok")]
    assert failed and "upload exploded" in failed[0]["error"]
    assert up_done == {"720p": 1001}
    assert any("480p" in w for w in (job.extra.get("warnings") or []))


def test_session_fallback_is_per_file(tmp_path, monkeypatch):
    from autoanime.services import jobs as jobs_mod
    monkeypatch.setattr(jobs_mod.config, "UPLOAD_CONCURRENCY", 2)
    spans, events = {}, []
    _setup_upload_fakes(monkeypatch, spans, events, session=True,
                        session_fail_paths=("/tmp/up_480p.mkv",))
    profiles = [FakeProfile("480p", "480p"), FakeProfile("720p", "720p")]
    encoded = [{"profile": p, "ok": True, "size": 1000 + i,
                "path": f"/tmp/up_{p.key}.mkv"} for i, p in enumerate(profiles)]
    (mgr, job, registered, file_rows, available, count, up_done) = \
        _upload_scenario(monkeypatch, tmp_path, encoded, FakePanel(), use_session=True)
    assert count == 2, "the session failure must not stop either file"
    by_key = {r[0]: r[1] for r in registered}
    assert by_key["480p"] == "session→bot", "failed session falls back to bot"
    assert by_key["720p"] == "user-session", "the healthy file stays on session"


def test_upload_engine_html_tracks_parallel_states():
    from autoanime.services import jobs as jobs_mod

    class P:
        def __init__(self, key, label):
            self.key, self.label, self.ext = key, label, "mkv"

    mgr = jobs_mod.JobManager()
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="u3")
    job.extra["_t0"] = time.monotonic() - 202.0
    encoded = [{"profile": P("480p", "480p"), "ok": True, "size": int(895.87 * 1024 * 1024)},
               {"profile": P("720p", "720p"), "ok": True, "size": int(214 * 1024 * 1024)},
               {"profile": P("1080p", "1080p"), "ok": True, "size": int(700 * 1024 * 1024)},
               {"profile": P("2160p", "2160p"), "ok": True, "size": int(1800 * 1024 * 1024)}]
    up_states = {"480p": {"percent": 80.0, "started": True},
                 "720p": {"percent": 10.0, "started": True},
                 "1080p": {"percent": 0.0, "started": False},
                 "2160p": {"percent": 0.0, "started": False}}
    html = mgr._upload_engine_html(job, encoded, up_states,
                                   {"2160p": int(1800 * 1024 * 1024)}, 3)
    assert "Uploaded" in html and "1.76 GB" in html
    assert "80%" in html and "10%" in html
    assert "2×Up" in html and "Done <b>1/4</b>" in html
    # the not-yet-started one is a waiting row, not an active one
    assert html.count("◌") == 1


def test_upload_engine_html_all_waiting():
    from autoanime.services import jobs as jobs_mod

    class P:
        def __init__(self, key, label):
            self.key, self.label, self.ext = key, label, "mkv"

    mgr = jobs_mod.JobManager()
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="u4")
    encoded = [{"profile": P("480p", "480p"), "ok": True, "size": 500}]
    html = mgr._upload_engine_html(job, encoded,
                                   {"480p": {"percent": 0.0, "started": False}}, {}, 0)
    assert "0×Up" in html and html.count("◌") == 1
