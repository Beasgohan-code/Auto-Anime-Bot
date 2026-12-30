"""Regression tests for pass 6: providers, search grouping, thumbnails, MKV,
subtitle muxing and the web API."""
from __future__ import annotations

import asyncio
from pathlib import Path


def _run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ search
def test_search_anime_annotates_cross_source_groups(monkeypatch):
    from autoanime.services import anime_search as svc

    providers = [("provA", "Provider A"), ("provB", "Provider B")]
    monkeypatch.setattr(svc, "available_anime_sources", lambda: providers)

    async def fake_one(pid, query, site_keys=None):
        if pid == "provA":
            return [{"title": "Solo Leveling", "id": "a1", "provider": "provA",
                     "source_name": "ProvA"}]
        return [{"title": "Solo Leveling", "id": "b1", "provider": "provB",
                 "source_name": "ProvB"},
                {"title": "Other Show", "id": "b2", "provider": "provB",
                 "source_name": "ProvB"}]

    monkeypatch.setattr(svc, "_search_one", fake_one)
    rows = _run(svc.search_anime("solo leveling"))
    solo = [r for r in rows if r["title"] == "Solo Leveling"]
    assert len(solo) == 2, "every site stays available as its own playable source"
    assert all(r["source_count"] == 2 for r in solo)
    assert {s["provider"] for s in solo[0]["sources"]} == {"provA", "provB"}
    other = next(r for r in rows if r["title"] == "Other Show")
    assert other["source_count"] == 1


def test_search_anime_accepts_comma_separated_sources(monkeypatch):
    from autoanime.services import anime_search as svc

    monkeypatch.setattr(svc, "available_anime_sources",
                        lambda: [("a", "A"), ("b", "B"), ("c", "C")])
    called = []

    async def fake_one(pid, query, site_keys=None):
        called.append(pid)
        return []

    monkeypatch.setattr(svc, "_search_one", fake_one)
    _run(svc.search_anime("q", source="a,c"))
    assert called == ["a", "c"]


# ------------------------------------------------------ thumbnail / upload
def test_upload_media_sends_mkv_as_document_with_thumbnail(monkeypatch, tmp_path):
    import config
    from autoanime.services import downloader

    video = tmp_path / "episode.mkv"
    video.write_bytes(b"0" * 2048)
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"thumb")
    monkeypatch.setattr(downloader, "probe_media",
                        lambda p: {"duration": 10, "width": 1280, "height": 720})
    calls = []

    class FakeClient:
        async def send_document(self, **kw):
            calls.append(("document", kw))
            return object()

        async def send_video(self, **kw):
            calls.append(("video", kw))
            return object()

    res = _run(downloader.upload_media(FakeClient(), 1, video, "cap",
                                       thumbnail=str(thumb)))
    assert res["parts"] == 1
    assert calls and calls[0][0] == "document", "MKV must be uploaded as a document"
    assert calls[0][1]["thumb"] == str(thumb)
    assert calls[0][1]["document"] == str(video)


def test_upload_media_generates_thumbnail_when_missing(monkeypatch, tmp_path):
    from autoanime.services import downloader

    video = tmp_path / "episode.mp4"
    video.write_bytes(b"0" * 2048)
    thumb = tmp_path / "auto.jpg"
    thumb.write_bytes(b"thumb")
    monkeypatch.setattr(downloader, "probe_media",
                        lambda p: {"duration": 10, "width": 1280, "height": 720})
    monkeypatch.setattr(downloader, "_auto_thumbnail", lambda p, c="": str(thumb))
    calls = []

    class FakeClient:
        async def send_video(self, **kw):
            calls.append(kw)
            return object()

        async def send_document(self, **kw):
            calls.append(kw)
            return object()

    _run(downloader.upload_media(FakeClient(), 1, video, "cap"))
    assert calls and calls[0].get("thumb") == str(thumb)


# --------------------------------------------------------------- subtitles
def test_subtitle_args_only_for_mkv():
    from autoanime.services.encoder import build_ffmpeg_cmd, QUALITY_PROFILES

    mkv = build_ffmpeg_cmd("in.mp4", "out.mkv", QUALITY_PROFILES["1080p HEVC"],
                           subtitles=["en.srt"])
    assert "-i" in mkv and "en.srt" in mkv and "-c:s" in mkv
    mp4 = build_ffmpeg_cmd("in.mp4", "out.mp4", QUALITY_PROFILES["1080p"],
                           subtitles=["en.srt"])
    assert "en.srt" not in mp4


def test_mux_subtitles_stream_copies_into_mkv(monkeypatch, tmp_path):
    from autoanime.services import encoder

    video = tmp_path / "v.mp4"
    video.write_bytes(b"x" * 2048)
    sub = tmp_path / "en.srt"
    sub.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n")
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        out = Path(cmd[-1])
        out.write_bytes(b"y" * 4096)

        class P:
            returncode = 0
            stderr = ""

        return P()

    monkeypatch.setattr(encoder.subprocess, "run", fake_run)
    res = encoder.mux_subtitles(video, [str(sub)], tmp_path / "out.mkv")
    assert res["ok"] and res["path"].endswith("out.mkv")
    assert "-c:v" in seen["cmd"] and "copy" in seen["cmd"]
    assert any(str(x).endswith("en.srt") for x in seen["cmd"])


# ---------------------------------------------------------------- web API
def test_webapp_health_reports_dynamic_counts():
    from fastapi.testclient import TestClient
    from webapp.main import app
    from tube_sources import TUBE_SOURCE_IDS

    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["tube_count"] == len(TUBE_SOURCE_IDS)
    assert "animeheaven" in data["anime_sources"]
    assert data["anime_site_count"] > 0


def test_webapp_anime_search_is_awaited(monkeypatch):
    from fastapi.testclient import TestClient
    from autoanime.services import anime_search as svc
    from webapp.main import app

    async def fake_search(q, source="all"):
        return [{"title": "Solo Leveling", "id": "a:1", "provider": "a",
                 "source_name": "SiteA", "source_count": 2,
                 "sources": [{"source_name": "SiteA"}, {"source_name": "SiteB"}]}]

    monkeypatch.setattr(svc, "search_anime", fake_search)
    client = TestClient(app)
    r = client.get("/api/search/anime?q=solo")
    assert r.status_code == 200
    body = r.json()
    assert body["results"][0]["title"] == "Solo Leveling"
    assert body["results"][0]["source_count"] == 2
