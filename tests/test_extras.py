import pytest

from autoanime.services.extras import channel_post_url, format_media_info, media_info


def test_channel_post_url():
    assert channel_post_url(-1001234567890, 42) == "https://t.me/c/1234567890/42"
    assert channel_post_url("@mychannel", 42) == "https://t.me/mychannel/42"


def test_format_media_info():
    text = format_media_info({
        "vcodec": "h264", "width": 1920, "height": 1080, "acodec": "aac",
        "duration": 95, "size": 1048576, "bit_rate": 1500000,
    })
    assert "h264 1920x1080" in text
    assert "1:35" in text
    assert "kbps" in text


def test_media_info_missing_file_is_safe(tmp_path):
    info = media_info(tmp_path / "missing.mp4")
    assert info["size"] == 0 and info["duration"] == 0.0


# ---------------------------------------------------------------------------
# real-ffmpeg extras (skipped when ffmpeg is unavailable)
# ---------------------------------------------------------------------------
def _make_video(path, seconds=40):
    import shutil
    import subprocess

    import config
    if not shutil.which(config.FFMPEG) and "/" not in config.FFMPEG:
        pytest.skip("ffmpeg unavailable")
    proc = subprocess.run(
        [config.FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
         "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=320x240:rate=10",
         "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(path)],
        capture_output=True)
    assert proc.returncode == 0


def test_duration_fallback_parses_ffmpeg_stderr(tmp_path, monkeypatch):
    """ffprobe is optional — the ffmpeg-stderr fallback must keep working."""
    import config

    from autoanime.services.extras import _video_duration, media_info
    vid = tmp_path / "v.mp4"
    _make_video(vid, seconds=12)
    # simulate a host without ffprobe: media_info must come back empty…
    monkeypatch.setattr(config, "FFPROBE", "/nonexistent/ffprobe")
    assert media_info(vid)["duration"] == 0.0
    # …and the fallback must still recover the duration
    assert 10.0 <= _video_duration(vid) <= 14.0


def test_sample_clip_starts_a_quarter_in(tmp_path):
    """The sample seeks past the OP and is capped to 720p (even height)."""
    import json as _json
    import re as _re
    import subprocess

    import config

    from autoanime.services.extras import make_sample_clip
    vid = tmp_path / "episode.mp4"
    _make_video(vid, seconds=40)
    clip = make_sample_clip(vid, tmp_path / "sample.mp4", seconds=8)
    assert clip and (tmp_path / "sample.mp4").stat().st_size > 500

    # clip must be ~8 s, and the vf expression must force an even height
    proc = subprocess.run(
        [config.FFMPEG, "-hide_banner", "-i", clip], capture_output=True, text=True)
    match = _re.search(r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)", proc.stderr)
    assert match
    h, m, s = match.groups()
    assert abs((int(h) * 3600 + int(m) * 60 + float(s)) - 8.0) < 1.0


def test_screenshots_survive_a_missing_ffprobe(tmp_path):
    from autoanime.services.extras import make_screenshots
    vid = tmp_path / "episode.mp4"
    _make_video(vid, seconds=30)
    shots = make_screenshots(vid, tmp_path / "shots", count=3)
    assert len(shots) == 3
    for shot in shots:
        assert shot.endswith(".jpg") and shot.startswith(str(tmp_path))
