"""Manga/manhua pipeline correctness (audit Phase 3).

Covers: generator inputs (a generator consumed twice must not produce an
empty file), corrupt-page skipping, accurate progress totals, output
validation, missing-page reporting, incomplete-chapter guard, page-list
dedupe/cap, download content-type/size guards and spool cleanup.
"""
import asyncio
import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from autoanime.services import manga as manga_service
from autoanime.services.manga import build_cbz, build_pdf


def _jpg(n=1, size=(40, 60)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (10 * n % 255, 20, 30)).save(buf, "JPEG")
    return buf.getvalue()


def _pages(n):
    return [_jpg(i + 1) for i in range(n)]


def _run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ generators
def test_build_cbz_accepts_a_generator(tmp_path):
    """Regression: list() over the iterable consumed it, then the write
    loop iterated an exhausted generator → an EMPTY cbz."""
    out = tmp_path / "gen.cbz"
    count = build_cbz(iter(_pages(4)), out)
    assert count == 4
    with zipfile.ZipFile(out) as zf:
        names = zf.namelist()
    assert len(names) == 4


def test_build_pdf_accepts_a_generator(tmp_path):
    out = tmp_path / "gen.pdf"
    count = build_pdf(iter(_pages(3)), out)
    assert count == 3
    assert out.read_bytes()[:4] == b"%PDF"


# ------------------------------------------------------------------ corrupt pages
def test_build_skips_corrupt_pages_and_counts(tmp_path):
    pages = [_jpg(1), b"not an image at all", _jpg(3), b"", _jpg(5)]
    out = tmp_path / "c.cbz"
    assert build_cbz(pages, out) == 3
    out2 = tmp_path / "c.pdf"
    assert build_pdf(pages, out2) == 3


def test_build_returns_zero_when_everything_corrupt(tmp_path):
    out = tmp_path / "bad.pdf"
    assert build_pdf([b"junk", b"junk2"], out) == 0


# ------------------------------------------------------------------ progress totals
def test_progress_totals_accurate_for_long_chapters(tmp_path):
    n = 60
    seen = []

    def cb(pct):
        seen.append(pct)

    out = tmp_path / "long.cbz"
    count = build_cbz(_pages(n), out, progress_cb=cb)
    assert count == n
    assert seen[-1] == pytest.approx(100.0)
    assert len(seen) == n, "one progress tick per page — totals must not drift"

    seen2 = []
    out2 = tmp_path / "long.pdf"
    count2 = build_pdf(_pages(n), out2, progress_cb=lambda p: seen2.append(p))
    assert count2 == n
    assert seen2[-1] == pytest.approx(100.0)


# ------------------------------------------------------------------ output validation
def test_pdf_output_is_valid_and_nonempty(tmp_path):
    out = tmp_path / "v.pdf"
    build_pdf(_pages(2), out)
    blob = out.read_bytes()
    assert len(blob) > 1024
    assert blob[:4] == b"%PDF"


def test_cbz_output_is_valid_zip_with_ordered_entries(tmp_path):
    out = tmp_path / "v.cbz"
    build_cbz(_pages(3), out)
    with zipfile.ZipFile(out) as zf:
        assert zf.testzip() is None
        names = zf.namelist()
    assert names == sorted(names)
    assert all(n.endswith((".jpg", ".png")) for n in names)


# ------------------------------------------------------------------ validation helper
def test_validate_chapter_file_rejects_garbage(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"PK\x03\x04 not a pdf")
    assert manga_service._validate_chapter_file(bad, "pdf") is not None

    tiny = tmp_path / "tiny.cbz"
    tiny.write_bytes(b"\\0" * 10)
    assert manga_service._validate_chapter_file(tiny, "cbz") is not None

    missing = tmp_path / "nope.pdf"
    assert manga_service._validate_chapter_file(missing, "pdf") is not None


def test_validate_chapter_file_accepts_real_outputs(tmp_path):
    good_pdf = tmp_path / "g.pdf"
    build_pdf(_pages(2), good_pdf)
    assert manga_service._validate_chapter_file(good_pdf, "pdf") is None

    good_cbz = tmp_path / "g.cbz"
    build_cbz(_pages(2), good_cbz)
    assert manga_service._validate_chapter_file(good_cbz, "cbz") is None


# ------------------------------------------------------------------ build_chapter
def _patch_build(monkeypatch, urls, blobs):
    async def fake_fetch(src, chapter, series):
        return urls

    async def fake_download(client, url, sem, referer=""):
        return blobs.get(url)

    monkeypatch.setattr(manga_service, "fetch_pages", fake_fetch)
    monkeypatch.setattr(manga_service, "_download_image", fake_download)


def test_build_chapter_reports_skipped_pages(tmp_path, monkeypatch):
    urls = [f"https://93.184.216.34/{i}.jpg" for i in range(4)]
    blobs = {urls[0]: _jpg(1), urls[1]: None, urls[2]: _jpg(3), urls[3]: _jpg(4)}
    _patch_build(monkeypatch, urls, blobs)

    async def run():
        return await manga_service.build_chapter(
            "src", {"title": "Ch"}, {"title": "S"}, tmp_path, fmt="cbz")

    res = _run(run())
    assert res["ok"] is True
    assert res["pages"] == 3
    assert res["skipped"] == 1


def test_build_chapter_fails_when_chapter_is_incomplete(tmp_path, monkeypatch):
    urls = [f"https://93.184.216.34/{i}.jpg" for i in range(4)]
    blobs = {u: None for u in urls}
    blobs[urls[0]] = _jpg(1)  # 3 of 4 pages missing
    _patch_build(monkeypatch, urls, blobs)

    async def run():
        return await manga_service.build_chapter(
            "src", {"title": "Ch"}, {"title": "S"}, tmp_path, fmt="pdf")

    res = _run(run())
    assert res["ok"] is False
    assert "incomplete" in res["error"].lower()
    assert res["skipped"] == 3


def test_build_chapter_spool_cleaned_even_when_build_fails(tmp_path, monkeypatch):
    urls = [f"https://93.184.216.34/{i}.jpg" for i in range(2)]
    _patch_build(monkeypatch, urls, {u: _jpg(i + 1) for i, u in enumerate(urls)})

    def boom(*a, **kw):
        raise RuntimeError("zip engine exploded")

    monkeypatch.setattr(manga_service, "build_pdf", boom)

    async def run():
        return await manga_service.build_chapter(
            "src", {"title": "Ch"}, {"title": "S"}, tmp_path, fmt="pdf")

    res = _run(run())
    assert res["ok"] is False
    assert not (tmp_path / ".pages").exists(), "spool must not leak on build failure"


# ------------------------------------------------------------------ fetch_pages guards
def test_fetch_pages_dedupes_and_caps(monkeypatch):
    import sources.compat as compat

    raw = ["https://93.184.216.34/1.jpg", "https://93.184.216.34/1.jpg", "https://93.184.216.34/2.jpg",
           "not-a-url", "ftp://s/3.jpg"] + [f"https://93.184.216.34/{i}.jpg" for i in range(300)]

    async def fake_resolve(scraper, chapter, series=None, timeout=60):
        return raw

    monkeypatch.setattr(compat, "resolve_pages", fake_resolve)
    monkeypatch.setattr(manga_service, "get_scraper", lambda sid: object())

    async def run():
        return await manga_service.fetch_pages("src", {}, {})

    pages = _run(run())
    assert len(pages) == len(set(pages)), "duplicates must be removed, order kept"
    assert len(pages) <= manga_service.config.MANGA_MAX_PAGES
    assert pages[0] == "https://93.184.216.34/1.jpg" and pages[1] == "https://93.184.216.34/2.jpg"


# ------------------------------------------------------------------ download guards
class FakeResp:
    def __init__(self, status=200, content=b"", ctype="image/jpeg"):
        self.status_code = status
        self.content = content
        self.headers = {"content-type": ctype}


class FakeClient:
    def __init__(self, resp):
        self._resp = resp

    async def get(self, url, **kw):
        return self._resp


def _noop_sem():
    import contextlib

    @contextlib.asynccontextmanager
    async def sem():
        yield

    return sem()


def test_download_image_rejects_html_page(monkeypatch):
    client = FakeClient(FakeResp(content=_jpg(), ctype="text/html"))
    res = _run(manga_service._download_image(client, "https://93.184.216.34/1.jpg", _noop_sem()))
    assert res is None


def test_download_image_accepts_octet_stream():
    client = FakeClient(FakeResp(content=_jpg(), ctype="application/octet-stream"))
    res = _run(manga_service._download_image(client, "https://93.184.216.34/1.jpg", _noop_sem()))
    assert res == client._resp.content


def test_download_image_rejects_oversized_page(monkeypatch):
    big = b"\\0" * (21 * 1024 * 1024)
    monkeypatch.setattr(manga_service.config, "MANGA_MAX_PAGE_MB", 20)
    client = FakeClient(FakeResp(content=big))
    res = _run(manga_service._download_image(client, "https://93.184.216.34/1.jpg", _noop_sem()))
    assert res is None


def test_download_image_rejects_error_status():
    client = FakeClient(FakeResp(status=404, content=_jpg()))
    res = _run(manga_service._download_image(client, "https://93.184.216.34/1.jpg", _noop_sem()))
    assert res is None
