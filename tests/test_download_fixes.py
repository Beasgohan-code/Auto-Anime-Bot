"""Regression tests for the download-failure fixes.

Covers the four defects seen in the production log:
  1. the resolver's Referer never reached the download engines (Cloudflare 403)
  2. the wget2 engine passed an option wget2 does not have
  3. yt-dlp never impersonated a browser on the Cloudflare challenge
  4. the N_m3u8DL-RE engine dropped the stream headers
plus the manga PDF builder that used to OOM-kill the instance.
"""

from __future__ import annotations

import base64
import http.server
import io
import os
import json
import shutil
import stat
from pathlib import Path

import pytest
@pytest.fixture(autouse=True)
def _allow_loopback_targets(monkeypatch):
    """Download-mechanics tests run a real server on 127.0.0.1; the SSRF
    guard is proven separately in tests/test_stream_url_guard.py."""
    from anime_sources import urlsafe
    monkeypatch.setattr(urlsafe, "assert_public_url", lambda url: url)

from anime_sources.base import SourceError
from anime_sources.hianime import XOR_KEY, HianimeSource
from autoanime.services import engines
from autoanime.services import manga as manga_service


# --------------------------------------------------------------------------- helpers
def _xor(data: bytes, key: bytes = XOR_KEY) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _fake_binary(tmp_path: Path, name: str, body: str) -> Path:
    """A stand-in binary that records its argv (one arg per line) and writes a file."""
    script = tmp_path / name
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "Path(sys.argv[0] + '.argv').write_text('\\n'.join(args))\n"
        + body
        + "\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _which(mapping: dict):
    real = shutil.which

    def which(cmd, *args, **kwargs):
        return mapping.get(cmd) or real(cmd, *args, **kwargs)

    return which


# --------------------------------------------------------------------------- 1. Referer
def test_hianime_streams_carry_the_referer_the_resolver_used(monkeypatch):
    """The HLS host answers 403 unless the request carries the embed Referer.

    The resolver already knows that header (it fetched the playlist with
    it) — the stream must ship with it, or every download engine is
    bounced by Cloudflare.
    """
    embed_url = "https://megacloud.tv/embed/abc123"
    payload = json.dumps({"src": "https://hls.dramahot.top/p/x/master.m3u8?v=1",
                          "subtitles": []}, separators=(",", ":"))
    blob = base64.b64encode(_xor(payload.encode())).decode()
    embed_page = f'window.__P="{blob}"'
    master_body = (
        "#EXTM3U\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080\n"
        "1080/index.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=1280x720\n"
        "720/index.m3u8\n"
    )

    src = HianimeSource()
    seen_headers: list[dict] = []

    def fake_get(url, headers=None):
        seen_headers.append(dict(headers or {}))
        if url == embed_url:
            return embed_page
        if url.startswith("https://hls.dramahot.top/"):
            return master_body
        raise AssertionError(f"unexpected GET {url}")

    def fake_fetch(path, headers=None):
        if path.startswith("/api/theme/episode/list/"):
            return 'ep-item data-number="29" data-id="777"'
        if path.startswith("/api/theme/episode/servers"):
            return ('server-item data-type="sub" data-server-name="ZokoAnime" '
                    f'data-hash="{base64.b64encode(embed_url.encode()).decode()}"')
        raise AssertionError(f"unexpected FETCH {path}")

    monkeypatch.setattr(src, "_get", fake_get)
    monkeypatch.setattr(src, "_fetch", fake_fetch)
    # keep the probe off the network and the MegaPlay fallback offline:
    # the probe picks the first candidate when every real probe fails
    import anime_sources.hianime as hianime_mod
    monkeypatch.setattr(hianime_mod, "probe_stream_headers",
                        lambda url, candidates, **kw: {
                            "User-Agent": "TEST-UA",
                            "Referer": candidates[0],
                        })
    from anime_sources import megacloud
    monkeypatch.setattr(megacloud, "megaplay_fallback", lambda *a, **k: None)

    resolved = src.resolve("https://hianime.at/watch/dragon-ball-123?ep=29")
    assert resolved.streams, "no stream resolved"
    for stream in resolved.streams:
        assert stream["headers"]["Referer"] == "https://megacloud.tv/"
        assert stream["headers"]["User-Agent"] == "TEST-UA"
    assert resolved.streams[0]["url"].endswith("/1080/index.m3u8")
    # the playlist itself was fetched with the very same header
    assert any(h.get("Referer") == "https://megacloud.tv/" for h in seen_headers)


def test_hianime_referer_reaches_the_download_engine(monkeypatch, tmp_path):
    """The headers on a resolved stream must reach the engine layer."""
    from anime_sources import streamdl

    seen: dict = {}

    def fake_download(url, dest_dir, filename, **kw):
        seen["headers"] = kw.get("headers")
        path = Path(dest_dir) / filename
        path.write_bytes(b"VIDEO")
        return {"ok": True, "path": str(path), "engine": "http", "bytes": 5}

    monkeypatch.setattr(engines, "download", fake_download)
    q = __import__("queue").Queue()
    streamdl.download_stream(
        "https://hls.example/master.m3u8",
        {"Referer": "https://megacloud.tv/"},
        tmp_path, "ep29", "Show EP 29", q,
    )
    assert seen["headers"] == {"Referer": "https://megacloud.tv/"}


# --------------------------------------------------------------------------- 2. wget2
def test_wget2_engine_uses_only_real_wget2_options(monkeypatch, tmp_path):
    """wget2 has no --show-progress — it exits 2 with "Unknown option"."""
    fake = _fake_binary(tmp_path, "wget2",
                        "out = args[args.index('-O') + 1] if '-O' in args else None\n"
                        "if out:\n"
                        "    Path(out).write_bytes(b'WGET2-DATA')\n")
    monkeypatch.setattr(engines.shutil, "which", _which({"wget2": str(fake)}))

    res = engines.download("https://cdn.example/file.mp4", tmp_path / "dl", "file.mp4",
                           headers={"Referer": "https://site.example/"},
                           order=["wget2"], kind="direct")
    assert res["engine"] == "wget2"
    assert Path(res["path"]).read_bytes() == b"WGET2-DATA"

    argv = Path(str(fake) + ".argv").read_text().splitlines()
    assert "--show-progress" not in argv
    assert "--continue" in argv
    assert "Referer: https://site.example/" in argv
    # wget2's default UA is blocked by most CDNs — send a browser one
    assert any(a.startswith("User-Agent:") and "Mozilla" in a for a in argv)


# --------------------------------------------------------------------------- 3. yt-dlp
def test_ytdlp_engine_impersonates_a_browser(monkeypatch, tmp_path):
    """Cloudflare 403 -> yt-dlp's own advice: generic:impersonate."""
    import yt_dlp

    seen: dict = {}

    class FakeYDL:
        def __init__(self, opts):
            seen.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=True):
            out = Path(seen["outtmpl"].replace("%(ext)s", "mp4"))
            out.write_bytes(b"YTDLP-DATA")
            return {"title": "x"}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    res = engines.download("https://hls.example/master.m3u8", tmp_path, "v.mp4",
                           order=["ytdlp"])
    assert res["engine"] == "ytdlp"
    assert seen["extractor_args"]["generic"]["impersonate"] == ["chrome"]


def test_ytdlp_engine_skips_impersonation_without_curl_cffi(monkeypatch, tmp_path):
    """Without curl_cffi yt-dlp refuses to impersonate — don't ask it to."""
    import yt_dlp

    seen: dict = {}

    class FakeYDL:
        def __init__(self, opts):
            seen.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=True):
            out = Path(seen["outtmpl"].replace("%(ext)s", "mp4"))
            out.write_bytes(b"YTDLP-DATA")
            return {}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setattr(engines, "curl_cffi_available", lambda: False)
    engines.download("https://hls.example/master.m3u8", tmp_path, "v.mp4", order=["ytdlp"])
    assert "extractor_args" not in seen


# --------------------------------------------------------------------------- 4. N_m3u8DL-RE
def test_nm3u8dlre_engine_forwards_headers(monkeypatch, tmp_path):
    fake = _fake_binary(tmp_path, "N_m3u8DL-RE",
                        "d = args[args.index('--save-dir') + 1]\n"
                        "n = args[args.index('--save-name') + 1]\n"
                        "Path(d, n + '.mp4').write_bytes(b'NM-DATA')\n")
    monkeypatch.setattr(engines.shutil, "which", _which({"N_m3u8DL-RE": str(fake)}))

    res = engines.download("https://hls.example/master.m3u8", tmp_path / "dl", "ep29.mkv",
                           headers={"Referer": "https://megacloud.tv/"},
                           order=["nm3u8dlre"])
    assert res["engine"] == "nm3u8dlre"
    assert Path(res["path"]).read_bytes() == b"NM-DATA"

    argv = Path(str(fake) + ".argv").read_text().splitlines()
    assert "Referer: https://megacloud.tv/" in argv
    assert "--auto-select" in argv
    assert "--no-log" in argv


# --------------------------------------------------------------------------- 5. manga PDF
def test_you_get_engine_sends_no_unsupported_flags(monkeypatch, tmp_path):
    """you-get's parser has no --header — it exits with "unrecognized arguments"."""
    fake = _fake_binary(tmp_path, "you-get",
                        "Path(args[-2] if '-O' in args else 'out').write_bytes(b'YG-DATA')\n")
    # the fake writes what you-get really does: <stem>.<ext>
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "Path(sys.argv[0] + '.argv').write_text('\\n'.join(args))\n"
        "d = args[args.index('-o') + 1]\n"
        "n = args[args.index('-O') + 1]\n"
        "Path(d, n + '.mp4').write_bytes(b'YG-DATA')\n"
    )
    fake.chmod(0o755)
    monkeypatch.setattr(engines.shutil, "which", _which({"you-get": str(fake)}))

    res = engines.download("https://site.example/watch/9", tmp_path / "dl", "ep9.mkv",
                           headers={"Referer": "https://site.example/"},
                           order=["you_get"])
    assert res["engine"] == "you_get"
    assert Path(res["path"]).read_bytes() == b"YG-DATA"

    argv = Path(str(fake) + ".argv").read_text().splitlines()
    assert "--header" not in argv
    assert "Referer: https://site.example/" not in argv


def test_axel_engine_forwards_headers(monkeypatch, tmp_path):
    fake = _fake_binary(tmp_path, "axel",
                        "out = args[args.index('-o') + 1]\n"
                        "Path(out).write_bytes(b'AXEL-DATA')\n")
    monkeypatch.setattr(engines.shutil, "which", _which({"axel": str(fake)}))

    res = engines.download("https://cdn.example/file.mp4", tmp_path / "dl", "file.mp4",
                           headers={"Referer": "https://site.example/"},
                           order=["axel"], kind="direct")
    assert res["engine"] == "axel"
    assert Path(res["path"]).read_bytes() == b"AXEL-DATA"

    argv = Path(str(fake) + ".argv").read_text().splitlines()
    assert "Referer: https://site.example/" in argv
    # the browser UA goes through --user-agent (axel already sends one)
    assert "--user-agent" in argv
    assert any(a.startswith("Mozilla") for a in argv)
    assert not any(a.startswith("User-Agent:") for a in argv)


def test_build_pdf_streams_pages_and_keeps_every_page(tmp_path):
    """The old builder decoded every page up front (~1 GB for 70 pages)."""
    from PIL import Image

    blobs = []
    for i in range(12):
        img = Image.new("RGB", (400, 600), (i * 7 % 255, 30, 60))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        blobs.append(buf.getvalue())

    out = tmp_path / "chapter.pdf"
    assert manga_service.build_pdf(blobs, out) == 12
    assert out.exists() and out.stat().st_size > 0

    # the file really holds 12 pages (Pillow cannot re-read PDFs, so count
    # the page objects in the raw file)
    raw = out.read_bytes()
    assert raw.count(b"/Type /Page\n") + raw.count(b"/Type /Page/") >= 12


def test_build_pdf_accepts_pages_spilled_to_disk(tmp_path):
    """build_chapter spools the pages to disk — the builder must cope."""
    from PIL import Image

    paths = []
    for i in range(4):
        img = Image.new("RGB", (300, 400), (i * 20 % 255, 10, 20))
        p = tmp_path / f"{i:04d}.page"
        img.save(p, "JPEG")
        paths.append(p)

    out = tmp_path / "chapter.pdf"
    assert manga_service.build_pdf(paths, out) == 4
    assert out.exists()


def test_build_cbz_accepts_pages_spilled_to_disk(tmp_path):
    from PIL import Image
    import zipfile

    paths = []
    for i in range(3):
        img = Image.new("RGB", (300, 400), (i * 20 % 255, 10, 20))
        p = tmp_path / f"{i:04d}.page"
        img.save(p, "JPEG")
        paths.append(p)

    out = tmp_path / "chapter.cbz"
    assert manga_service.build_cbz(paths, out) == 3
    with zipfile.ZipFile(out) as zf:
        assert len(zf.namelist()) == 3


@pytest.mark.parametrize("fmt", ["pdf", "cbz"])
def test_build_chapter_spools_pages_and_cleans_up(tmp_path, monkeypatch, fmt):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (300, 400), (10, 20, 30)).save(buf, "JPEG")
    payload = buf.getvalue()

    async def fake_fetch_pages(source_id, chapter, series):
        return ["https://img.example/1.jpg", "https://img.example/2.jpg"]

    async def fake_download_image(client, url, sem, referer=""):
        return payload

    monkeypatch.setattr(manga_service, "fetch_pages", fake_fetch_pages)
    monkeypatch.setattr(manga_service, "_download_image", fake_download_image)

    import asyncio

    res = asyncio.run(manga_service.build_chapter(
        "flamecomics", {"title": "Ch 1"}, {"title": "Series", "url": "https://s/"},
        tmp_path, fmt=fmt,
    ))
    assert res["ok"] is True and res["pages"] == 2
    assert Path(res["path"]).exists()
    # the page spool is scratch space and must not survive the build
    assert not (tmp_path / ".pages").exists()


# --------------------------------------------------------------------------- 6. end to end
class _RefererHLSHandler(http.server.BaseHTTPRequestHandler):
    """An HLS host that behaves like the Cloudflare-fronted one: 403 without
    the Referer the resolver used, 200 with it."""

    payload = b"SEGMENT-DATA" * 100

    def log_message(self, *args):  # noqa: D401
        return

    def do_GET(self):  # noqa: N802
        referer = self.headers.get("Referer")
        if referer != self.server.expected_referer:
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path = self.path.split("?")[0]      # real masters carry ?v= tokens
        if path.endswith("master.m3u8"):
            body = ("#EXTM3U\n"
                    "#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080\n"
                    "1080.m3u8\n").encode()
        else:
            body = self.payload
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def referer_hls_server():
    import http.server
    import threading

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RefererHLSHandler)
    port = httpd.server_address[1]
    httpd.expected_referer = f"http://127.0.0.1:{port}/"
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_resolved_stream_downloads_from_a_referer_protected_host(monkeypatch, tmp_path,
                                                                 referer_hls_server):
    """The production failure, end to end.

    A Cloudflare-fronted HLS host answers 403 to every engine that does not
    send the embed Referer.  Before the fix the resolver used that header
    for itself and dropped it for the download, so all ten engines failed
    with "HTTP 403" and the job died.
    """
    base = referer_hls_server
    embed_url = f"{base}/embed/abc123"
    master = f"{base}/p/x/master.m3u8?v=1"
    payload = json.dumps({"src": master, "subtitles": []}, separators=(",", ":"))
    blob = base64.b64encode(_xor(payload.encode())).decode()

    src = HianimeSource()

    def fake_get(url, headers=None):
        if url == embed_url:
            return f'window.__P="{blob}"'
        if url.startswith(base):
            return ("#EXTM3U\n"
                    "#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080\n"
                    "1080.m3u8\n")
        raise AssertionError(f"unexpected GET {url}")

    def fake_fetch(path, headers=None):
        if path.startswith("/api/theme/episode/list/"):
            return 'ep-item data-number="29" data-id="777"'
        if path.startswith("/api/theme/episode/servers"):
            return ('server-item data-type="sub" data-server-name="ZokoAnime" '
                    f'data-hash="{base64.b64encode(embed_url.encode()).decode()}"')
        raise AssertionError(f"unexpected FETCH {path}")

    monkeypatch.setattr(src, "_get", fake_get)
    monkeypatch.setattr(src, "_fetch", fake_fetch)

    resolved = src.resolve("https://hianime.at/watch/dragon-ball-123?ep=29")
    stream = resolved.streams[0]
    assert stream["headers"]["Referer"] == f"{base}/"

    # the plain engine without the header is still bounced …
    with pytest.raises(engines.EngineError) as exc:
        engines.download(stream["url"], tmp_path / "no-ref", "x.mp4",
                         headers={}, order=["http"], kind="direct")
    assert "403" in str(exc.value)

    # … while the resolved stream (header included) goes through
    res = engines.download(stream["url"], tmp_path / "with-ref", "ep29.mp4",
                           headers=stream["headers"], order=["http"], kind="direct")
    assert res["ok"] is True
    assert Path(res["path"]).read_bytes() == _RefererHLSHandler.payload


# --------------------------------------------------------------------------- 7. binary fetch
def test_fetch_binary_picks_the_platform_asset_and_extracts(tmp_path, monkeypatch):
    """The old script pointed at a dead repo and only understood .zip assets."""
    import importlib.util
    import sys
    import tarfile

    spec = importlib.util.spec_from_file_location(
        "fetch_binary", str(Path(__file__).resolve().parent.parent / "scripts" / "fetch_binary.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    platform_fragment, binary_name = mod._target()

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        payload = b"#!/bin/sh\necho n_m3u8dlre\n"
        info = tarfile.TarInfo(binary_name)
        info.size = len(payload)
        tf.addfile(info, io.BytesIO(payload))
    archive = buf.getvalue()

    class FakeResp:
        def __init__(self, payload=None, status=200):
            self._payload = payload
            self.status_code = status
            self.content = archive

        def json(self):
            return self._payload

    def fake_get(url, **kwargs):
        if "api.github.com" in url:
            return FakeResp(payload={"assets": [
                {"name": f"N_m3u8DL-RE_v0.6.0-beta_{platform_fragment}_20260629.tar.gz",
                 "browser_download_url": "https://example.invalid/asset.tar.gz"},
                {"name": "N_m3u8DL-RE_v0.6.0-beta_win-x64_20260629.zip",
                 "browser_download_url": "https://example.invalid/other.zip"},
            ]})
        return FakeResp()

    monkeypatch.setattr(mod.requests, "get", fake_get)
    target = tmp_path / "bin"
    monkeypatch.setattr(sys, "argv", ["fetch_binary.py", str(target)])

    assert mod.main() == 0
    out = target / binary_name
    assert out.exists() and out.read_bytes().startswith(b"#!/bin/sh")
    assert os.access(out, os.X_OK)


def test_fetch_binary_survives_a_dead_repo(tmp_path, monkeypatch):
    """Every repo may be gone — the script must fail softly, not explode."""
    import importlib.util
    import sys

    spec = importlib.util.spec_from_file_location(
        "fetch_binary2", str(Path(__file__).resolve().parent.parent / "scripts" / "fetch_binary.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class FakeResp:
        status_code = 404
        content = b""

        def json(self):
            return {}

    monkeypatch.setattr(mod.requests, "get", lambda url, **kw: FakeResp())
    monkeypatch.setattr(sys, "argv", ["fetch_binary.py", str(tmp_path / "bin")])
    assert mod.main() == 1


# --------------------------------------------------------------------------- 8. probe
def test_probe_stream_headers_finds_the_working_referer(referer_hls_server):
    """The probe must verify candidates against the real playlist.

    The CDN accepts exactly one Referer; the probe tries each candidate
    and returns the header set that fetched the playlist.
    """
    from anime_sources.base import probe_stream_headers

    winner = probe_stream_headers(
        f"{referer_hls_server}/p/x/master.m3u8?v=1",
        ["https://wrong-one.example/",
         "https://wrong-two.example/",
         f"{referer_hls_server}/",        # <- the host expects this one
         None],
    )
    assert winner["Referer"] == f"{referer_hls_server}/"
    assert winner["User-Agent"]


def test_probe_stream_headers_best_guess_when_everything_fails():
    """A dead host must not raise — the first candidate is the best guess."""
    from anime_sources.base import probe_stream_headers

    winner = probe_stream_headers(
        "https://127.0.0.1:9/dead/master.m3u8",
        ["https://first.example/", None],
        timeout=(1, 2),
    )
    assert winner["Referer"] == "https://first.example/"
    assert winner["User-Agent"]


def test_probe_stream_headers_accepts_none_candidate(referer_hls_server):
    """A host that serves without any Referer is handled too."""
    import http.server
    import threading

    from anime_sources.base import probe_stream_headers

    class NoRefererHandler(_RefererHLSHandler):
        def do_GET(self):  # noqa: N802 — this CDN wants no Referer at all
            if self.headers.get("Referer"):
                self.send_response(403)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = b"#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1,RESOLUTION=1x1\n0.m3u8\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), NoRefererHandler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        winner = probe_stream_headers(
            f"http://127.0.0.1:{port}/p/x/master.m3u8",
            ["https://wrong.example/", None],
        )
        assert "Referer" not in winner
        assert winner["User-Agent"]
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_hianime_megaplay_fallback_uses_the_probed_headers(monkeypatch):
    """The MegaPlay/vidwish route must ship the probe's header set."""
    from anime_sources import megacloud

    embed_hash = base64.b64encode(b"https://gone.example/embed/x").decode()
    probed = {"User-Agent": "TEST-UA", "Referer": "https://vidwish.live/stream/x"}

    def fake_fetch(path, headers=None):
        if path.startswith("/api/theme/episode/list/"):
            return 'ep-item data-number="29" data-id="777"'
        if path.startswith("/api/theme/episode/servers"):
            return ('server-item data-type="sub" data-server-name="ZokoAnime" '
                    f'data-hash="{embed_hash}"')
        raise AssertionError(f"unexpected FETCH {path}")

    src = HianimeSource()
    monkeypatch.setattr(src, "_fetch", fake_fetch)
    monkeypatch.setattr(src, "_get", lambda *a, **k: (_ for _ in ()).throw(
        SourceError("embed gone")))
    monkeypatch.setattr(megacloud, "megaplay_fallback", lambda *a, **k: {
        "file": "https://hls.dramahot.top/p/x/master.m3u8?v=1",
        "tracks": [], "referer": "https://vidwish.live/",
        "headers": probed,
    })

    resolved = src.resolve("https://hianime.at/watch/one-piece-123?ep=29")
    assert resolved.streams, "fallback stream missing"
    stream = resolved.streams[0]
    assert stream["url"] == "https://hls.dramahot.top/p/x/master.m3u8?v=1"
    assert stream["headers"] == probed
