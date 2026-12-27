"""LIVE ENCODE ENGINE panel (owner-specified UI) + parallel encodes.

The encode phase gets the owner's mock made real: a per-quality live
table (Enc/Up stages, speed, speedup, bytes, ETA), done/failed rows
with sizes, a SYSTEM strip (CPU/RAM) and a braille spinner — rendered
with richgram markup.  Encodes run up to ENCODE_CONCURRENCY in
parallel; failures stay isolated per quality.
"""
import asyncio
import time

import pytest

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
def test_upload_engine_html_shows_uploaded_and_up_rows():
    from autoanime.services import jobs as jobs_mod

    class P:
        def __init__(self, key, label):
            self.key, self.label, self.ext = key, label, "mkv"

    mgr = jobs_mod.JobManager()
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="u1")
    job.extra["_t0"] = time.monotonic() - 202.0
    encoded = [{"profile": P("480p", "480p"), "ok": True, "size": int(895.87 * 1024 * 1024)},
               {"profile": P("720p", "720p"), "ok": True, "size": int(214 * 1024 * 1024)}]
    html = mgr._upload_engine_html(job, encoded, "720p",
                                   {"percent": 35.0}, {"480p": int(895.87 * 1024 * 1024)}, 3)
    assert "Uploaded" in html and "895.87 MB" in html
    assert "720ᴘ" in html and "35%" in html
    assert "Done <b>1/2</b>" in html and "1×Up" in html
    assert "3m 22s" in html


def test_upload_engine_html_zero_good_files_is_safe():
    from autoanime.services import jobs as jobs_mod
    mgr = jobs_mod.JobManager()
    job = jobs_mod.Job(kind="episode", user_id=1, chat_id=1, title="T", id="u2")
    html = mgr._upload_engine_html(job, [], None, {"percent": 0}, {}, 0)
    assert "LIVE ENCODE ENGINE" in html
