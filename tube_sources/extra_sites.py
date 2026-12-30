"""Additional live tube sources (verified search -> page -> stream).

Every source in this module resolves through plain HTTP / HTML / JSON
parsing — no proof-of-work or anti-bot bypass is used.  Sites whose players
are gated behind nhplayer.com or a custom canvas player are intentionally
not registered here (see README for the probe evidence).
"""

from __future__ import annotations

import html as html_lib
import re
import urllib.parse

from tube_sources.base import (
    ResolvedStream, TubeError, TubeResult, TubeSource, UA, anchors, clean_title,
    find_iframes, find_media_urls, http_get, page_title, pick_media, post_get,
)


def _clean(text: str) -> str:
    return html_lib.unescape(text or "").replace("\\/", "/")


def _best_mp4(html: str, pattern: str, *, prefer_high: bool = True) -> str:
    """Pick the highest-quality mp4 URL matching ``pattern``."""
    urls = []
    for m in re.finditer(pattern, _clean(html), re.I):
        u = html_lib.unescape(m.group(1) if m.groups() else m.group(0))
        u = u.rstrip("\"'<> \t\r\n")
        if u and u not in urls:
            urls.append(u)
    if not urls:
        return ""
    if not prefer_high:
        return urls[0]

    def score(u: str) -> int:
        m = re.search(r"(\d{3,4})p", u)
        return int(m.group(1)) if m else 0

    return max(urls, key=score)


# ---------------------------------------------------------------------------
# Hanime1.me — search ?query=, watch?v=, signed vdownload.hembed.com mp4s
# ---------------------------------------------------------------------------
class Hanime1Tube(TubeSource):
    id = "hanime1"
    name = "Hanime1"
    base_url = "https://hanime1.me/"
    search_url = "https://hanime1.me/search?query={q}"
    search_re = r"/watch\?v=\d+"
    exclude_re = r"/(search|genre|tags?|previews|contact|copyright|2257)(/|\?|$)"

    def _parse_search(self, html: str, page_url: str, limit: int) -> list[TubeResult]:
        out, seen = [], set()
        base = "https://hanime1.me"
        for url, text, poster in anchors(html, page_url):
            if not re.search(self.search_re, url, re.I):
                continue
            if url in seen:
                continue
            seen.add(url)
            title = text
            if not title or title == "Untitled":
                m = re.search(r"[?&]v=(\d+)", url)
                title = f"Hanime1 video {m.group(1)}" if m else "Hanime1 video"
            out.append(TubeResult(title=title, url=url, source=self.id,
                                  source_name=self.name, poster=poster))
            if len(out) >= limit:
                break
        return out

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        best = _best_mp4(html, r'(https?://vdownload\.hembed\.com/\d+-\d+p\.mp4\?[^"\'\s<>]+)')
        if not best:
            best = _best_mp4(html, r'(https?://[^"\'\s<>]+?\.mp4\?secure=[^"\'\s<>]+)')
        if best:
            return self._resolved(best, page_url=url, title=page_title(html),
                                  referer="https://hanime1.me/", ext="mp4")
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# HentaiWorld.tv — /search?q=, /videos/<slug>, cdn video.mp4 + hls master
# ---------------------------------------------------------------------------
class HentaiWorldTube(TubeSource):
    id = "hentaiworld"
    name = "HentaiWorld"
    base_url = "https://hentaiworld.tv/"
    search_url = "https://hentaiworld.tv/search?q={q}"
    search_re = r"/videos/[a-z0-9-]+"
    exclude_re = r"/(search|series|genres?|tags?|categories|about|dmca|contact)(/|\?|$)"

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        h = _clean(html)
        m = re.search(r'(https://cdn\.hentaiworld\.tv/videos/[^"\'\s<>]+/hls/master\.m3u8[^"\'\s<>]*)', h)
        if m:
            return self._resolved(m.group(1), page_url=url, title=page_title(html),
                                  referer="https://hentaiworld.tv/", ext="m3u8")
        m = re.search(r'(https://cdn\.hentaiworld\.tv/videos/[^"\'\s<>]+/video\.mp4[^"\'\s<>]*)', h)
        if m:
            return self._resolved(m.group(1), page_url=url, title=page_title(html),
                                  referer="https://hentaiworld.tv/", ext="mp4")
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# HentaiBros.net — WordPress ?s=, root-slug video page with a direct mp4
# ---------------------------------------------------------------------------
class HentaiBrosTube(TubeSource):
    id = "hentaibros"
    name = "HentaiBros"
    base_url = "https://hentaibros.net/"
    search_url = "https://hentaibros.net/?s={q}"
    search_re = r"https?://hentaibros\.net/[a-z0-9-]{4,}/?$"
    exclude_re = (r"/(hentai-list|anime|blog|feed|genre|genres|tag|tags|category|"
                  r"wp-|login|register|dmca|contact|privacy|about|page)(/|\?|$)")
    prefer = ("mp4", "m3u8")

    def _parse_search(self, html: str, page_url: str, limit: int) -> list[TubeResult]:
        out, seen = [], set()
        for url, text, poster in anchors(html, page_url):
            path = urllib.parse.urlparse(url).path.strip("/")
            if not path or "/" in path or not re.match(r"^[a-z0-9-]{4,}$", path, re.I):
                continue
            if re.search(self.exclude_re, "/" + path + "/", re.I):
                continue
            if any(x in path for x in ("hentai-list", "wp-", "feed")):
                continue
            key = url.rstrip("/")
            if key in seen:
                continue
            seen.add(key)
            title = text if text and text != "Untitled" else clean_title(path.replace("-", " "))
            out.append(TubeResult(title=title, url=url, source=self.id,
                                  source_name=self.name, poster=poster))
            if len(out) >= limit:
                break
        return out

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        media = find_media_urls(html)
        chosen = pick_media(media, self.prefer)
        if chosen:
            ext = "m3u8" if ".m3u8" in chosen.lower() else "mp4"
            return self._resolved(chosen, page_url=url, title=page_title(html),
                                  referer="https://hentaibros.net/", ext=ext)
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# HentaiSea.com — /search?q=, /video/<slug>, direct /stream/<id>.mp4
# ---------------------------------------------------------------------------
class HentaiSeaTube(TubeSource):
    id = "hentaisea"
    name = "HentaiSea"
    base_url = "https://hentaisea.com/"
    search_url = "https://hentaisea.com/search?q={q}"
    search_re = r"/video/[a-z0-9-]+"
    exclude_re = r"/(search|genre|genres|tag|tags|category|series|latest|random|login)(/|\?|$)"
    prefer = ("mp4", "m3u8")

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        m = re.search(r'(https://hentaisea\.com/stream/\d+\.mp4[^"\'\s<>]*)', _clean(html))
        if m:
            return self._resolved(m.group(1), page_url=url, title=page_title(html),
                                  referer="https://hentaisea.com/", ext="mp4")
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# Hentai-Moon.com — POST /search/ (q=), /videos/<id>/<slug>, get_file mp4s
# ---------------------------------------------------------------------------
class HentaiMoonTube(TubeSource):
    id = "hentaimoon"
    name = "HentaiMoon"
    base_url = "https://hentai-moon.com/"
    search_url = "https://hentai-moon.com/search/"
    search_re = r"/videos/\d+/[a-z0-9-]+"
    exclude_re = r"/(categories|category|tags?|search|login|signup|rss|dmca|contact)(/|\?|$)"
    prefer = ("mp4", "m3u8")

    def search(self, query: str, limit: int | None = None) -> list[TubeResult]:
        query = (query or "").strip()
        if not query:
            return []
        limit = limit or self.search_limit
        try:
            r = post_get(self.search_url, data={"q": query},
                         referer=self.base_url, timeout=25)
        except Exception as exc:  # noqa: BLE001
            raise TubeError(f"{self.id}: search failed: {exc}") from exc
        if r.status_code >= 400:
            raise TubeError(f"{self.id}: search HTTP {r.status_code}")
        rows = self._parse_search(r.text, r.url, limit * 4)
        # The site returns a mixed "recommended + matching" grid; keep the
        # rows whose title/url actually contains a query token first.
        words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if w]

        def matches(row: TubeResult) -> bool:
            hay = (row.title + " " + row.url).lower()
            return any(w in hay for w in words)

        filtered = [r for r in rows if matches(r)]
        return (filtered or rows)[:limit]

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        best = _best_mp4(html, r'(https://hentai-moon\.com/get_file/[^"\'\s<>]+?\.mp4[^"\'\s<>]*)')
        if best:
            return self._resolved(best, page_url=url, title=page_title(html),
                                  referer="https://hentai-moon.com/", ext="mp4")
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# HentaiMama.io — WordPress ?s=, /tvshows/ -> /episodes/, admin-ajax player
# ---------------------------------------------------------------------------
class HentaiMamaTube(TubeSource):
    id = "hentaimama"
    name = "HentaiMama"
    base_url = "https://hentaimama.io/"
    search_url = "https://hentaimama.io/?s={q}"
    search_re = r"https://hentaimama\.io/(?:tvshows|episodes)/[a-z0-9-]+/"
    exclude_re = r"/(tvshows|episodes|wp-|feed|genre|genres|tag|tags|category|page|my-account)(/|\?|$)"
    prefer = ("mp4", "m3u8")

    def _parse_search(self, html: str, page_url: str, limit: int) -> list[TubeResult]:
        out, seen = [], set()
        for url, text, poster in anchors(html, page_url):
            m = re.match(r"(https://hentaimama\.io/(tvshows|episodes)/[a-z0-9-]+/)", url, re.I)
            if not m:
                continue
            clean_url = m.group(1)
            if clean_url in seen:
                continue
            seen.add(clean_url)
            title = text if text and text != "Untitled" else clean_title(
                clean_url.rstrip("/").rsplit("/", 1)[-1].replace("-", " "))
            out.append(TubeResult(title=title, url=clean_url, source=self.id,
                                  source_name=self.name, poster=poster))
            if len(out) >= limit:
                break
        return out

    @staticmethod
    def player_iframe(ajax_payload: str) -> str:
        """Extract the embed iframe URL from the admin-ajax JSON response."""
        text = _clean(ajax_payload).replace('\\"', '"')
        m = re.search(r'<iframe[^>]+src=["\']([^"\']+)["\']', text, re.I)
        return html_lib.unescape(m.group(1)) if m else ""

    def resolve(self, url: str) -> ResolvedStream:
        r = http_get(url, referer=self.base_url, timeout=30)
        if r.status_code >= 400:
            raise TubeError(f"{self.id}: page HTTP {r.status_code}")
        html = r.text
        page_url = r.url
        m = re.search(r'data-post=["\'](\d+)["\']', html)
        if not m:
            # series page: follow the episode link for THIS series (the page
            # also lists recommended episodes from other shows in the sidebar)
            slug = urllib.parse.urlparse(page_url).path.rstrip("/").rsplit("/", 1)[-1]
            ep_links = [link for link, _t, _p in anchors(html, page_url)
                        if "/episodes/" in link]
            ep_links.sort(key=lambda link: 0 if slug and slug in link else 1)
            for link in ep_links[:1]:
                r2 = http_get(link, referer=self.base_url, timeout=30)
                if r2.status_code < 400:
                    html, page_url = r2.text, r2.url
                    m = re.search(r'data-post=["\'](\d+)["\']', html)
                break
        if not m:
            return self.parse_stream(html, page_url)
        post_id = m.group(1)
        iframe = ""
        for i in range(4):
            try:
                aj = post_get("https://hentaimama.io/wp-admin/admin-ajax.php",
                              data={"action": "get_player_contents", "a": post_id, "i": i},
                              referer=page_url, timeout=20)
            except Exception:  # noqa: BLE001
                continue
            iframe = self.player_iframe(aj.text)
            if iframe:
                break
        if not iframe:
            return self.parse_stream(html, page_url)
        emb = http_get(iframe, referer=page_url, timeout=25)
        res = self.parse_stream(emb.text, page_url)
        if res and res.stream_url:
            res.headers["Referer"] = "https://hentaimama.io/"
            return res
        raise TubeError(f"{self.id}: embed exposed no stream")

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        clean = _clean(html)
        # embed pages carry the episode mp4 on gdvid / javprovider; page
        # thumbnails use .mp4_snapshot_*.webp and must never be picked
        best = _best_mp4(clean, r'(https?://(?:gdvid\.info|na-\d+\.javprovider\.com|[a-z0-9.-]*javprovider\.com)/[^"\'\s<>]+?\.mp4(?:\?[^"\'\s<>]*)?)')
        if not best:
            best = _best_mp4(clean, r'(https?://[^"\'\s<>]+?/(?:S|videos|stream)/[^"\'\s<>]+?\.mp4(?:\?[^"\'\s<>]*)?)')
        if best and "preview" not in best.lower() and "_snapshot_" not in best.lower():
            return self._resolved(best, page_url=url, title=page_title(html),
                                  referer="https://hentaimama.io/", ext="mp4")
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# Hanime.moe — WordPress ?s=, /videos/<slug>, vimbed embed -> HLS master
# ---------------------------------------------------------------------------
class HanimeMoeTube(TubeSource):
    id = "hanimemoe"
    name = "Hanime.moe"
    base_url = "https://hanime.moe/"
    search_url = "https://hanime.moe/?s={q}"
    search_re = r"https://hanime\.moe/videos/[a-z0-9-]+"
    exclude_re = r"/(videos|series|search|genres?|tags?|wp-|feed|page)(/|\?|$)"

    def _parse_search(self, html: str, page_url: str, limit: int) -> list[TubeResult]:
        out, seen = [], set()
        for url, text, poster in anchors(html, page_url):
            m = re.match(r"(https://hanime\.moe/videos/[a-z0-9-]+)", url, re.I)
            if not m:
                continue
            clean_url = m.group(1)
            if clean_url in seen:
                continue
            seen.add(clean_url)
            out.append(TubeResult(title=text if text and text != "Untitled" else clean_title(
                clean_url.rsplit("/", 1)[-1].replace("-", " ")),
                url=clean_url, source=self.id, source_name=self.name, poster=poster))
            if len(out) >= limit:
                break
        return out

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        ifr = find_iframes(html, url)
        for f in ifr:
            if "vimbed" not in f and "embed" not in f:
                continue
            try:
                emb = http_get(f, referer=url, timeout=25)
            except Exception:  # noqa: BLE001
                continue
            h = _clean(emb.text)
            m = re.search(r'(https?://[^"\'\s<>]+?\.m3u8[^"\'\s<>]*)', h)
            if m:
                return self._resolved(m.group(1), page_url=url, title=page_title(html),
                                      referer="https://hanime.moe/", ext="m3u8")
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# HentaiVideos.net — WordPress ?s=, root-slug episode page, direct mp4
# ---------------------------------------------------------------------------
class HentaiVideosTube(TubeSource):
    id = "hentaivideos"
    name = "HentaiVideos"
    base_url = "https://hentaivideos.net/"
    search_url = "https://hentaivideos.net/?s={q}"
    search_re = r"https://hentaivideos\.net/[a-z0-9-]{6,}"
    exclude_re = (r"/(wp-|feed|genre|genres|tag|tags|category|page|login|register|"
                  r"dmca|contact|privacy|about|imp|frames)(/|\?|$)")
    prefer = ("mp4", "m3u8")

    def _parse_search(self, html: str, page_url: str, limit: int) -> list[TubeResult]:
        out, seen = [], set()
        for url, text, poster in anchors(html, page_url):
            m = re.match(r"(https://hentaivideos\.net/[a-z0-9-]{6,})/?$", url, re.I)
            if not m:
                continue
            tail = m.group(1).split("/", 3)[-1]
            if re.search(self.exclude_re, "/" + tail + "/", re.I):
                continue
            clean_url = m.group(1)
            if clean_url in seen or not text or text.lower() == "bookmark":
                continue
            seen.add(clean_url)
            out.append(TubeResult(title=text, url=clean_url, source=self.id,
                                  source_name=self.name, poster=poster))
            if len(out) >= limit:
                break
        return out

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        media = find_media_urls(html)
        chosen = pick_media(media, self.prefer)
        if chosen:
            return self._resolved(chosen, page_url=url, title=page_title(html),
                                  referer="https://hentaivideos.net/",
                                  ext="m3u8" if ".m3u8" in chosen.lower() else "mp4")
        return super().parse_stream(html, url)


# ---------------------------------------------------------------------------
# HentaiStream.com — WordPress ?s= on tube host, /frames/ iframe -> direct mp4
# ---------------------------------------------------------------------------
class HentaiStreamTube(TubeSource):
    id = "hentaistream"
    name = "HentaiStream"
    base_url = "https://tube.hentaistream.com/"
    search_url = "https://tube.hentaistream.com/?s={q}"
    search_re = r"https://tube\.hentaistream\.com/[a-z0-9-]{6,}"
    exclude_re = (r"/(wp-|feed|genre|genres|tag|tags|category|page|login|register|"
                  r"dmca|contact|privacy|about|frames|new|hentaidvd|hentai-news|"
                  r"anime-porn-reviews|hentai-top-lists|porn-games|hentai-manga)(/|\?|$)")
    prefer = ("mp4", "m3u8")

    def _parse_search(self, html: str, page_url: str, limit: int) -> list[TubeResult]:
        import urllib.parse as _up
        q = (_up.parse_qs(_up.urlparse(page_url).query).get("s") or [""])[0].lower()
        words = [w for w in re.split(r"[^a-z0-9]+", q) if len(w) > 2]
        out, seen = [], set()
        for url, text, poster in anchors(html, page_url):
            m = re.match(r"(https://tube\.hentaistream\.com/[a-z0-9-]{6,})/?$", url, re.I)
            if not m or not text or text.lower() == "bookmark":
                continue
            clean_url = m.group(1)
            tail = clean_url.split("com/", 1)[-1]
            if re.search(self.exclude_re, "/" + tail + "/", re.I):
                continue
            if words and not any(w in (clean_url + " " + text).lower() for w in words):
                continue
            if clean_url in seen:
                continue
            seen.add(clean_url)
            out.append(TubeResult(title=text, url=clean_url, source=self.id,
                                  source_name=self.name, poster=poster))
            if len(out) >= limit:
                break
        return out

    def parse_stream(self, html: str, url: str) -> ResolvedStream:
        media = find_media_urls(html)
        chosen = pick_media(media, self.prefer)
        if chosen:
            return self._resolved(chosen, page_url=url, title=page_title(html),
                                  referer="https://tube.hentaistream.com/",
                                  ext="m3u8" if ".m3u8" in chosen.lower() else "mp4")
        for f in find_iframes(html, url):
            if "/frames/" not in f:
                continue
            try:
                emb = http_get(f, referer=url, timeout=25)
            except Exception:  # noqa: BLE001
                continue
            chosen = pick_media(find_media_urls(emb.text), self.prefer)
            if chosen:
                return self._resolved(chosen, page_url=url, title=page_title(html),
                                      referer="https://tube.hentaistream.com/",
                                      ext="m3u8" if ".m3u8" in chosen.lower() else "mp4")
        return super().parse_stream(html, url)
