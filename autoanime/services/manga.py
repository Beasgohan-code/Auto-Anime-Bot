"""Manga / manhua source service — all upstream scrapers behind one API."""

from __future__ import annotations

import asyncio
import io
import logging
import shutil
import zipfile
from pathlib import Path

import httpx
from PIL import Image

import config
from autoanime.utils.formatting import sanitize_filename

log = logging.getLogger("autoanime.manga")

ADULT_SOURCES = {
    "imhentai", "asmhentai", "hentaifox", "allporncomic", "pornhwaz",
    "hentaixdickgirl",
    "komikdewasaart",
    "komikdewasak",
    "komikindo",
    "komikmu",
    "leermanhwas",
    "mangasusu",
    "manhwaclub",
    "sasangeyou",
    "tmomanhwa",
}

_REGISTRY: dict[str, dict] | None = None


def _registry() -> dict[str, dict]:
    global _REGISTRY
    if _REGISTRY is not None:
        return _REGISTRY
    import sources as pkg  # noqa: WPS433 — heavy import (71 scrapers), once
    reg: dict[str, dict] = {}
    for cls_name in getattr(pkg, "__all__", []):
        cls = getattr(pkg, cls_name, None)
        if not isinstance(cls, type):
            continue
        # A scraper may declare its own id / display name / adult flag; the
        # arena-branch catalog does (ids like "8muses" are not class names).
        sid = getattr(cls, "source_id", "") or cls_name.replace("Webs", "").lower()
        name = getattr(cls, "display_name", "") or cls_name.replace("Webs", "")
        adult = bool(getattr(cls, "adult", False)) or sid in ADULT_SOURCES
        reg[sid] = {
            "id": sid,
            "name": name,
            "cls": cls,
            "instance": None,
            "adult": adult,
        }
    _REGISTRY = reg
    return reg


def get_scraper(source_id: str):
    reg = _registry()
    entry = reg.get(source_id)
    if not entry:
        raise KeyError(f"unknown manga source: {source_id}")
    if entry["instance"] is None:
        entry["instance"] = entry["cls"]()
    return entry["instance"]


def source_name(source_id: str) -> str:
    entry = _registry().get(source_id)
    return entry["name"] if entry else source_id.title()


def list_manga_sources(include_adult: bool | None = None) -> list[dict]:
    if include_adult is None:
        include_adult = config.MANGA_ADULT_SOURCES
    return [
        {"id": e["id"], "name": e["name"], "adult": e["adult"]}
        for e in _registry().values()
        if include_adult or not e["adult"]
    ]


async def _search_one(source_id: str, query: str) -> list[dict]:
    scraper = get_scraper(source_id)

    def work():
        return asyncio.run(scraper.search(query))

    try:
        found = await asyncio.wait_for(asyncio.to_thread(work), timeout=config.MANGA_SEARCH_TIMEOUT)
    except Exception as exc:  # noqa: BLE001
        log.debug("manga search %s failed: %s", source_id, exc)
        return []
    name = source_name(source_id)
    out = []
    for item in found or []:
        if not isinstance(item, dict):
            continue
        url = item.get("url") or item.get("link") or item.get("href") or ""
        title = item.get("title") or item.get("name") or item.get("manga_title") or "Unknown"
        if not url and not item.get("manga_id") and not item.get("slug"):
            continue
        out.append({
            "source": source_id,
            "source_name": name,
            "title": str(title).strip() or "Unknown",
            "url": url,
            "poster": item.get("poster") or item.get("cover") or item.get("image") or "",
            "raw": item,
        })
    return out


async def search_manga(query: str, sources: list[str] | None = None,
                       include_adult: bool | None = None, limit: int = 40) -> list[dict]:
    """Search many sources at once; returns a flat list of results."""
    query = str(query or "").strip()
    if not query:
        return []
    allowed = list_manga_sources(include_adult)
    ids = [s["id"] for s in allowed]
    if sources:
        ids = [s for s in ids if s in sources]
    sem = asyncio.Semaphore(24)

    async def guarded(sid):
        async with sem:
            return await _search_one(sid, query)

    chunks = await asyncio.gather(*(guarded(sid) for sid in ids), return_exceptions=True)
    results, seen = [], set()
    for chunk in chunks:
        if isinstance(chunk, Exception):
            continue
        for r in chunk:
            key = (r["source"], r["url"] or r["title"].lower())
            if key in seen:
                continue
            seen.add(key)
            results.append(r)
            if len(results) >= limit:
                return results
    return results


# ---------------------------------------------------------------------------
# series + chapters (both scraper generations via sources.compat)
# ---------------------------------------------------------------------------
def _norm_chapters(chapters) -> list[dict]:
    from sources.compat import _norm_chapter
    out = []
    for i, ch in enumerate(chapters or [], 1):
        c = _norm_chapter(ch, i)
        if c:
            out.append(c)
    return out


async def resolve_series(source_id: str, seed: dict | None = None,
                         ident: str | None = None) -> dict | None:
    """Return {title, url, cover, chapters:[{title, url, num}], _legacy_data}."""
    scraper = get_scraper(source_id)
    seed = seed or {}
    ident = ident or seed.get("url") or seed.get("manga_id") or seed.get("slug") or ""
    if not ident:
        return None

    # modern scrapers: get_manga(url|id)
    if callable(getattr(scraper, "get_manga", None)):
        try:
            manga = await asyncio.wait_for(scraper.get_manga(ident), timeout=60)
        except Exception as exc:  # noqa: BLE001
            log.info("get_manga failed %s: %s", source_id, exc)
            manga = None
        if manga:
            title = manga.get("title") or seed.get("title") or "Unknown"
            return {
                "id": manga.get("id") or ident,
                "title": title,
                "url": manga.get("url") or seed.get("url") or ident,
                "cover": manga.get("cover") or manga.get("poster") or seed.get("poster") or "",
                "chapters": _norm_chapters(manga.get("chapters") or []),
                "_legacy_data": manga,
            }

    # legacy scrapers: get_chapters(seed) -> iter_chapters(data)
    if not callable(getattr(scraper, "get_chapters", None)):
        return None
    data = dict(seed)
    data.setdefault("url", ident)
    try:
        enriched = await asyncio.wait_for(scraper.get_chapters(dict(data)), timeout=60)
    except Exception as exc:  # noqa: BLE001
        log.info("get_chapters failed %s: %s", source_id, exc)
        enriched = None
    if isinstance(enriched, dict):
        data.update(enriched)
    elif isinstance(enriched, list):
        data["chapters"] = enriched

    raw = []
    if callable(getattr(scraper, "iter_chapters", None)):
        try:
            res = scraper.iter_chapters(data, 1)
            raw = await res if asyncio.iscoroutine(res) else res
        except Exception as exc:  # noqa: BLE001
            log.debug("iter_chapters failed %s: %s", source_id, exc)
    if not raw:
        raw = data.get("chapters") or []
    return {
        "id": data.get("manga_id") or data.get("slug") or ident,
        "title": data.get("title") or data.get("manga_title") or seed.get("title") or "Unknown",
        "url": data.get("url") or ident,
        "cover": data.get("poster") or data.get("cover") or seed.get("poster") or "",
        "chapters": _norm_chapters(raw),
        "_legacy_data": data,
    }


async def fetch_pages(source_id: str, chapter: dict, series: dict) -> list[str]:
    from sources.compat import resolve_pages
    scraper = get_scraper(source_id)
    try:
        pages = await resolve_pages(scraper, chapter, series, timeout=90)
    except Exception as exc:  # noqa: BLE001
        log.warning("pages failed %s: %s", source_id, exc)
        return []
    return [p for p in (pages or []) if isinstance(p, str) and p.startswith("http")]


# ---------------------------------------------------------------------------
# page download + PDF / CBZ build
# ---------------------------------------------------------------------------
async def _download_image(client: httpx.AsyncClient, url: str, sem: asyncio.Semaphore,
                          referer: str = "") -> bytes | None:
    async with sem:
        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
            if referer:
                headers["Referer"] = referer
            r = await client.get(url, headers=headers, timeout=30, follow_redirects=True)
            if r.status_code == 200 and len(r.content) > 500:
                return r.content
        except Exception:  # noqa: BLE001
            return None
    return None


def _page_bytes(item) -> bytes:
    """Page source -> bytes.  Items are raw bytes or a path on disk."""
    if isinstance(item, (bytes, bytearray, memoryview)):
        return bytes(item)
    return Path(item).read_bytes()


def build_pdf(images_bytes, out_path: Path, max_width: int = 1600,
              progress_cb=None) -> int:
    """Stream the pages into a PDF — one decoded page in RAM at a time.

    The previous version decoded every page, kept them all in a list and
    wrote them in one go: a 70-page chapter at 1600px peaked at ~1 GB RSS
    and the OOM killer took the whole bot down with it (the host only sees
    the instance restarting, never a Python traceback).  Pillow's PDF
    driver can append to an existing file, so each page is written as it is
    decoded and released right after.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    total = len(images_bytes) if hasattr(images_bytes, "__len__") else 0
    for item in images_bytes:
        try:
            with Image.open(io.BytesIO(_page_bytes(item))) as src:
                src.load()
                img = src.convert("RGB")
        except Exception:  # noqa: BLE001
            continue
        try:
            if img.width > max_width:
                h = int(img.height * max_width / img.width)
                resized = img.resize((max_width, h), Image.LANCZOS)
                img.close()
                img = resized
            if written == 0:
                img.save(out_path, "PDF", resolution=100.0)
            else:
                with open(out_path, "r+b") as fh:
                    img.save(fh, "PDF", append=True, resolution=100.0)
            written += 1
            if progress_cb and total:
                try:
                    progress_cb(written / total * 100.0)
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            continue
        finally:
            try:
                img.close()
            except Exception:  # noqa: BLE001
                pass
    return written


def build_cbz(images_bytes, out_path: Path, progress_cb=None) -> int:
    total = max(1, len(list(images_bytes)))
    count = 0
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_STORED) as zf:
        for i, item in enumerate(images_bytes, 1):
            try:
                img = Image.open(io.BytesIO(_page_bytes(item)))
                img.load()
                ext = (img.format or "JPEG").lower()
                ext = "jpg" if ext == "jpeg" else ext
                buf = io.BytesIO()
                img.convert("RGB").save(buf, "JPEG" if ext == "jpg" else "PNG", quality=92)
                zf.writestr(f"{i:03d}.{ext}", buf.getvalue())
                count += 1
            except Exception:  # noqa: BLE001
                continue
            if progress_cb:
                try:
                    progress_cb(count / total * 100.0)
                except Exception:  # noqa: BLE001
                    pass
    return count


async def build_chapter(source_id: str, chapter: dict, series: dict,
                        out_dir: str | Path, fmt: str = "pdf",
                        progress_cb=None) -> dict:
    """Download all pages and build a PDF/CBZ. Returns {'ok','path','pages','error'}.

    ``progress_cb(percent, stage)`` fires per page with the stage name —
    ``"Downloading pages"`` while fetching, then ``"Building PDF"`` /
    ``"Building CBZ"`` — so the UI can show every phase of the job
    instead of freezing at 100% while the file is being assembled.
    """
    def _cb(pct, stage=None):
        if progress_cb:
            try:
                progress_cb(pct, stage)
            except Exception:  # noqa: BLE001
                pass

    pages = await fetch_pages(source_id, chapter, series)
    if not pages:
        return {"ok": False, "error": "No page images found for this chapter."}
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    page_dir = out_dir / ".pages"
    page_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(6)
    blobs: list = [None] * len(pages)
    done = 0
    referer = series.get("url") or ""
    async with httpx.AsyncClient(follow_redirects=True) as client:
        async def one(i, url):
            nonlocal done
            blob = await _download_image(client, url, sem, referer)
            if blob:
                # spill to disk: keeping every page of a long chapter in RAM
                # was the other half of the OOM that restarted the instance
                try:
                    target = page_dir / f"{i:04d}.page"
                    target.write_bytes(blob)
                    blob = target
                except OSError:
                    pass
            blobs[i] = blob
            done += 1
            _cb(done / len(pages) * 100, "Downloading pages")
        await asyncio.gather(*(one(i, u) for i, u in enumerate(pages)))

    good = [b for b in blobs if b]
    if not good:
        shutil.rmtree(page_dir, ignore_errors=True)
        return {"ok": False, "error": "Pages could not be downloaded."}
    title = sanitize_filename(f"{series.get('title', 'chapter')} - {chapter.get('title', 'chapter')}")
    fmt = (fmt or "pdf").lower()
    out_path = out_dir / f"{title}.{'cbz' if fmt == 'cbz' else 'pdf'}"
    build_stage = "Building CBZ" if fmt == "cbz" else "Building PDF"
    _cb(0.0, build_stage)
    if fmt == "cbz":
        count = await asyncio.to_thread(
            build_cbz, good, out_path,
            progress_cb=lambda p: _cb(p, build_stage))
    else:
        count = await asyncio.to_thread(
            build_pdf, good, out_path,
            progress_cb=lambda p: _cb(p, build_stage))
    # the page spool is scratch space — the chapter file is what ships
    shutil.rmtree(page_dir, ignore_errors=True)
    if not count or not out_path.exists():
        return {"ok": False, "error": "Could not build the chapter file."}
    return {"ok": True, "path": str(out_path), "pages": count, "size": out_path.stat().st_size}
