"""Encoding output validation (audit Phase 2 — encoding).

A quality must not be reported as successful just because the ffmpeg
process exited 0: the output must be probed and match the profile.
"""
from pathlib import Path

import pytest

from autoanime.services import encoder
from autoanime.services.encoder import QualityProfile, validate_encode_output


def _prof(height=1080):
    return QualityProfile(key="1080", label="1080p", height=height,
                          vcodec="libx264", crf=20, preset="fast",
                          audio_bitrate="128k", ext="mp4")


def _probe(**kw):
    base = {"duration": 10.0, "width": 1920, "height": 1080,
            "has_audio": True, "vcodec": "h264"}
    base.update(kw)
    return base


def test_validate_accepts_good_output(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    res = validate_encode_output(f, _prof(), probe=_probe(), source_duration=10.0)
    assert res["ok"] is True
    assert res["meta"]["height"] == 1080
    assert res["meta"]["vcodec"] == "h264"


def test_validate_rejects_zero_duration(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    res = validate_encode_output(f, _prof(), probe=_probe(duration=0.0), source_duration=10.0)
    assert res["ok"] is False
    assert "duration" in res["error"].lower()


def test_validate_rejects_missing_video_stream(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    res = validate_encode_output(f, _prof(), probe=_probe(height=0, vcodec=""), source_duration=10.0)
    assert res["ok"] is False
    assert "video" in res["error"].lower()


def test_validate_rejects_truncated_output(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    res = validate_encode_output(f, _prof(), probe=_probe(duration=3.0), source_duration=10.0)
    assert res["ok"] is False
    assert "truncated" in res["error"].lower()


def test_validate_rejects_oversized_output(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    res = validate_encode_output(f, _prof(height=480),
                                 probe=_probe(height=1080), source_duration=10.0)
    assert res["ok"] is False
    assert "resolution" in res["error"].lower()


def test_validate_rejects_failed_downscale(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    res = validate_encode_output(f, _prof(height=1080),
                                 probe=_probe(height=480), source_duration=10.0,
                                 source_height=1920)
    assert res["ok"] is False
    assert "downscale" in res["error"].lower()


def test_validate_allows_no_upscale_of_small_source(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    # 360p source encoded with a 720p profile stays 360p — by design
    res = validate_encode_output(f, _prof(height=720),
                                 probe=_probe(height=360), source_duration=10.0,
                                 source_height=360)
    assert res["ok"] is True


def test_validate_allows_odd_height_rounding(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 4096)
    # x265 pads odd heights to even — ±2 px tolerance is expected
    res = validate_encode_output(f, _prof(height=1079),
                                 probe=_probe(height=1080), source_duration=10.0)
    assert res["ok"] is True


def test_validate_rejects_tiny_file(tmp_path):
    f = tmp_path / "out.mp4"
    f.write_bytes(b"\0" * 100)
    res = validate_encode_output(f, _prof(), probe=_probe(), source_duration=10.0)
    assert res["ok"] is False


def test_encode_video_reports_probe_meta(monkeypatch, tmp_path):
    """encode_video must attach the probed output meta to its result."""
    calls = {"validate": 0}

    def fake_validate(path, profile, probe=None, source_duration=None, source_height=None):
        calls["validate"] += 1
        return {"ok": True, "meta": {"duration": 10.0, "width": 1920, "height": 1080,
                                     "has_audio": True, "vcodec": "h264"}}

    class FakeProc:
        returncode = 0
        stdout = iter([])
        stderr = None

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(encoder.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(encoder.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(encoder.os.path, "exists", lambda p: True)
    monkeypatch.setattr(encoder, "probe_media", lambda p: _probe())
    monkeypatch.setattr(encoder, "validate_encode_output", fake_validate)

    out = tmp_path / "out.mp4"
    out.write_bytes(b"\0" * 4096)
    res = encoder.encode_video(tmp_path / "in.mp4", out, _prof(), job_id="job-x")
    assert res["ok"] is True
    assert res["meta"]["height"] == 1080
    assert calls["validate"] == 1


def test_encode_video_marks_failed_validation(monkeypatch, tmp_path):
    def fake_validate(path, profile, probe=None, source_duration=None, source_height=None):
        return {"ok": False, "error": "output truncated", "meta": {}}

    class FakeProc:
        returncode = 0
        stdout = iter([])
        stderr = None

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(encoder.subprocess, "Popen", lambda *a, **kw: FakeProc())
    monkeypatch.setattr(encoder.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    monkeypatch.setattr(encoder.os.path, "exists", lambda p: True)
    monkeypatch.setattr(encoder, "probe_media", lambda p: _probe())
    monkeypatch.setattr(encoder, "validate_encode_output", fake_validate)

    out = tmp_path / "out.mp4"
    out.write_bytes(b"\0" * 4096)
    res = encoder.encode_video(tmp_path / "in.mp4", out, _prof(), job_id="job-x")
    assert res["ok"] is False
    assert "truncated" in res["error"]


@pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None,
                    reason="ffmpeg binary not available in this environment")
def test_encode_video_real_ffmpeg_integration(tmp_path):
    """Real ffmpeg: encode a 1s test clip and validate the output."""
    import subprocess as sp
    src = tmp_path / "src.mp4"
    gen = sp.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                  "-f", "lavfi", "-i", "color=c=red:s=160x120:d=1.0",
                  "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src)],
                 capture_output=True, timeout=120)
    if gen.returncode != 0 or not src.exists():
        pytest.skip(f"could not generate test clip: {gen.stderr[-120:]!r}")
    out = tmp_path / "enc.mp4"
    res = encoder.encode_video(src, out, _prof(height=120), timeout=120)
    assert res["ok"] is True, res.get("error")
    assert res["meta"]["height"] == 120
    assert res["meta"]["duration"] > 0.5
    assert res["size"] > 1024
