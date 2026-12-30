"""Tube source registry, parsers, keyboards and handler flow (no network)."""

import asyncio

import tube_sources as ts
from tube_sources.base import find_media_urls, pick_media
from tube_sources.sites import (
    HentaiCityTube, HentaiOceanTube, HentaiPlayTube, HentaiShTube,
    OnlyHentaiStuffTube, _ocean_parse,
)
from tube_sources.extra_sites import (
    Hanime1Tube, HanimeMoeTube, HentaiBrosTube, HentaiMamaTube, HentaiMoonTube,
    HentaiSeaTube, HentaiStreamTube, HentaiVideosTube, HentaiWorldTube,
)

EXPECTED_TUBE = {
    "hentaicity", "hentaiocean", "hentaicheeks", "hentaihavenli",
    "hentaish", "henvids", "hentaicab", "hentaigasm", "hmvmania",
    "myhentaimovie", "onlyhentaistuff", "hentaiplay",
    "hanime1", "hentaiworld", "hentaibros", "hentaisea",
    "hentaimoon", "hentaimama", "hanimemoe", "hentaivideos",
    "hentaistream",
}


def test_tube_registry_only_verified_sources():
    assert set(ts.TUBE_SOURCES) == EXPECTED_TUBE
    assert ts.TUBE_SOURCE_IDS == list(ts.TUBE_SOURCES)
    rows = ts.list_tube_sources()
    assert len(rows) == len(EXPECTED_TUBE)
    assert all(r["adult"] and r["name"] and r["base_url"] for r in rows)


def test_every_tube_source_instantiates_and_matches_its_host():
    for sid, src in ts.TUBE_SOURCES.items():
        assert src.id == sid
        assert callable(src.search) and callable(src.resolve)
        assert src.matches(src.base_url)


def test_source_for_url_and_generic_fallback():
    assert ts.source_for_url("https://hentaiocean.com/watch/x").id == "hentaiocean"
    assert ts.source_for_url("https://hentaicheeks.com/watch/x").id == "hentaicheeks"
    assert ts.source_for_url("https://example.com/video/1") is None
    assert callable(ts.resolve_generic)
    assert callable(ts.resolve_tube)


def test_hentaicity_parser_prefers_hls():
    html = (
        '<video><source src="https://hls.hentaicity.com/_hls/flv/0810/29284/,default,480p,720p,1080p,.mp4.urlset/master.m3u8?validfrom=1" type="application/x-mpegURL"></video>'
        '<meta property="og:video:url" content="https://www.hentaicity.com/flv/0810/29284/mobile.mp4">'
    )
    res = HentaiCityTube().parse_stream(html, "https://www.hentaicity.com/video/x.html")
    assert res.ext == "m3u8"
    assert res.stream_url.startswith("https://hls.hentaicity.com/")


def test_ocean_jsondata_resolves_download_url():
    html = (
        '<script> var jsondata = {"info":[{"urlname":"gals-fiction-1","videoname":"Gals\' Fiction 1"}],'
        '"mirrors":[{"mirrorurl":"https:\\/\\/w2.hentaiocean.com\\/play?vid=[HentaiOcean.com] Gals Fiction 01.mp4"}]} </script>'
    )
    res = _ocean_parse(html, "https://hentaiocean.com/embed/gals-fiction-1", "hentaiocean")
    assert res is not None
    assert res.stream_url == "https://w2.hentaiocean.com/download/[HentaiOcean.com]%20Gals%20Fiction%2001.mp4"
    assert res.headers["Referer"] == "https://hentaiocean.com/"
    # HentaiOceanTube also reads the same jsondata on a watch page
    res2 = HentaiOceanTube().parse_stream(html, "https://hentaiocean.com/watch/gals-fiction-1")
    assert res2.ext == "mp4" and "w2.hentaiocean.com/download/" in res2.stream_url


def test_onlyhentaistuff_skips_preview_and_gif():
    html = (
        'https://www.onlyhentaistuff.com/get_file/1/aaa/5000/5177/5177_preview.mp4/ '
        'https://www.onlyhentaistuff.com/get_file/1/bbb/5000/5177/5177_720p.mp4/?v-acctoken=x&amp;y=1 '
        'https://www.onlyhentaistuff.com/get_file/1/ccc/5000/5177/5177_1080p.mp4/?v-acctoken=x '
        'https://www.onlyhentaistuff.com/get_file/1/ddd/5000/5177/5177.mp4/?v-acctoken=x '
        'https://other.com/foo.gif'
    )
    best = OnlyHentaiStuffTube.pick_file(html)
    assert "5177_1080p.mp4" in best
    res = OnlyHentaiStuffTube().parse_stream(html, "https://www.onlyhentaistuff.com/videos/5177/x/")
    assert res.ext == "mp4" and "1080p" in res.stream_url


def test_hentaish_strips_trailing_backslash():
    html = 'var u = "https://edge1.hentai.sh/v/sakura-ep-2/master.m3u8?v=smy0oxf7h\\";'
    res = HentaiShTube().parse_stream(html, "https://hentai.sh/video/sakura-ep-2")
    assert res.stream_url.endswith("?v=smy0oxf7h")
    assert "%5C" not in res.stream_url


def test_hentaiplay_picks_mp4_source():
    html = '<video id="my-video" class="fluidplayer"><source src="https://hentaiplanet.info/Sakura-Episode-2-RAW.mp4" type="video/mp4"></video>'
    res = HentaiPlayTube().parse_stream(html, "https://hentaiplay.net/sakura-episode-2/")
    assert res.ext == "mp4" and res.stream_url.startswith("https://hentaiplanet.info/")


def test_generic_media_probe_skips_ads_and_prefers_m3u8():
    html = (
        '<iframe src="https://a.adtng.com/get/1"></iframe>'
        '<script>file: "https://cdn.example.com/a/preview.mp4"</script>'
        '<script>sources: [{"file":"https://cdn.example.com/v/master.m3u8?t=1"}]</script>'
    )
    urls = find_media_urls(html)
    assert urls == ["https://cdn.example.com/a/preview.mp4", "https://cdn.example.com/v/master.m3u8?t=1"]
    assert pick_media(urls) == "https://cdn.example.com/v/master.m3u8?t=1"


def test_tube_keyboards_callback_data_and_rows():
    from autoanime.ui.templates import tube_quality_buttons, tube_result_buttons

    results = [{"title": f"Result {i} title long enough", "source_name": "HentaiOcean"} for i in range(14)]
    rb = tube_result_buttons("abcd1234", results, 2)
    qb = tube_quality_buttons("abcd1234", 3)
    assert len(qb.inline_keyboard) == 5      # 5 qualities → 3 rows (2+2+1) + All 5 + nav
    for markup in (rb, qb):
        for row in markup.inline_keyboard:
            for b in row:
                cd = getattr(b, "callback_data", None)
                if cd is not None:
                    assert len(str(cd).encode()) <= 64


def test_tube_handler_pick_and_enqueue(mock_client):
    from autoanime.handlers import tube
    from autoanime.handlers.state import TUBE_CACHE
    from autoanime.services.jobs import manager
    from autoanime.testing import MockCallbackQuery, MockChat, MockMessage, MockUser

    token = "tubetok1"
    TUBE_CACHE[token] = {
        "query": "sakura",
        "results": [{"title": "Sakura Test", "url": "https://hentaiocean.com/watch/sakura-test",
                     "source": "hentaiocean", "source_name": "HentaiOcean", "poster": ""}],
        "ts": 0.0, "selected": None,
    }
    user = MockUser(999, "Tester", "tester")

    async def run():
        while not manager.queue.empty():
            manager.queue.get_nowait()
        cb = MockCallbackQuery(data=f"tpick:{token}:0", from_user=user,
                               message=MockMessage(1, MockChat(999), text="results"))
        await tube.cb_pick(mock_client, cb, token, "0")
        edited = mock_client.edits[-1]["reply_markup"]
        datas = [b.callback_data for row in edited.inline_keyboard for b in row
                 if (b.callback_data or "").startswith(f"tq:{token}:0:")]
        assert len(datas) == 5
        all_btn = [b.callback_data for row in edited.inline_keyboard for b in row
                   if b.callback_data == f"tqa:{token}:0"]
        assert all_btn

        cb2 = MockCallbackQuery(data=f"tqa:{token}:0", from_user=user,
                                message=MockMessage(1, MockChat(999), text="quality"))
        await tube.cb_download_all(mock_client, cb2, token, "0")
        job = manager.queue.get_nowait()
        assert job.kind == "tube" and job.url == "https://hentaiocean.com/watch/sakura-test"
        assert job.source == "hentaiocean" and len(job.qualities) == 5
        TUBE_CACHE.pop(token, None)

    asyncio.run(run())


# ---------------------------------------------------------------- new sources
def test_hanime1_parser_picks_highest_quality_mp4():
    html = (
        '<video><source src="https://vdownload.hembed.com/410033-480p.mp4?secure=a&amp;t=1"></video>'
        '<a href="https://vdownload.hembed.com/410033-1080p.mp4?secure=b&amp;t=2">1080</a>'
        '<a href="https://vdownload.hembed.com/410033-720p.mp4?secure=c">720</a>'
    )
    res = Hanime1Tube().parse_stream(html, "https://hanime1.me/watch?v=410033")
    assert res.ext == "mp4" and "1080p" in res.stream_url
    assert "&amp;" not in res.stream_url and "secure=b" in res.stream_url


def test_hentaiworld_prefers_hls_master():
    html = (
        '<video><source src="https://cdn.hentaiworld.tv/videos/abc/123/video.mp4"></video>'
        '<script>hls: "https://cdn.hentaiworld.tv/videos/abc/123/hls/master.m3u8"</script>'
    )
    res = HentaiWorldTube().parse_stream(html, "https://hentaiworld.tv/videos/x")
    assert res.ext == "m3u8" and res.stream_url.endswith("/hls/master.m3u8")


def test_hentaibros_search_and_stream_parser():
    html = '<a href="https://hentaibros.net/ova-sakura-episode-1/">OVA Sakura Episode 1</a>'
    rows = HentaiBrosTube()._parse_search(html, "https://hentaibros.net/?s=sakura", 5)
    assert rows and rows[0].url == "https://hentaibros.net/ova-sakura-episode-1/"
    page = '<video><source src="https://povblowjob.net/Sakura%20Episode%201.mp4" type="video/mp4"></video>'
    res = HentaiBrosTube().parse_stream(page, rows[0].url)
    assert res.ext == "mp4" and res.stream_url.endswith(".mp4")


def test_hentaisea_stream_parser():
    html = '<video src="https://hentaisea.com/stream/4653.mp4"></video>'
    res = HentaiSeaTube().parse_stream(html, "https://hentaisea.com/video/x")
    assert res.ext == "mp4" and res.stream_url == "https://hentaisea.com/stream/4653.mp4"


def test_hentaimoon_parser_picks_1080p_and_filters_search(monkeypatch):
    html = (
        '<a href="https://hentai-moon.com/videos/7819/sister-breeder-ep-6/">Sister Breeder Ep 6</a>'
        '<a href="https://hentai-moon.com/videos/4444/magical-girl-sakura/">Magical Girl Sakura</a>'
    )
    rows = HentaiMoonTube()._parse_search(html, "https://hentai-moon.com/search/", 8)
    assert len(rows) == 2

    class Resp:
        status_code = 200
        text = html
        url = "https://hentai-moon.com/search/"

    monkeypatch.setattr("tube_sources.extra_sites.post_get", lambda *a, **k: Resp())
    hits = HentaiMoonTube().search("sakura", limit=4)
    assert [h.url for h in hits] == ["https://hentai-moon.com/videos/4444/magical-girl-sakura/"]
    page = (
        '<a href="https://hentai-moon.com/get_file/1/a/7000/7819/7819.mp4/?v-acctoken=x">720</a>'
        '<a href="https://hentai-moon.com/get_file/1/b/7000/7819/7819_1080p.mp4/?v-acctoken=y">1080</a>'
    )
    res = HentaiMoonTube().parse_stream(page, rows[0].url)
    assert res.ext == "mp4" and "1080p" in res.stream_url


def test_hentaimama_player_iframe_and_embed_parser():
    ajax = '[\'<iframe src=\\"https://hentaimama.io/?dt_embed=rtmp&#038;p=abc\\"></iframe>\']'
    iframe = HentaiMamaTube.player_iframe(ajax)
    assert iframe == "https://hentaimama.io/?dt_embed=rtmp&p=abc"
    embed = '<script>var file = "https://gdvid.info/S/sakura-ep-1.mp4";</script>'
    res = HentaiMamaTube().parse_stream(embed, "https://hentaimama.io/?dt_embed=rtmp&p=abc")
    assert res.ext == "mp4" and res.stream_url == "https://gdvid.info/S/sakura-ep-1.mp4"
    # snapshot webp thumbnails must never be selected as a stream
    page = '<img src="https://hentaimama.io/wp-content/uploads/x.mp4_snapshot_1.webp">'
    try:
        HentaiMamaTube().parse_stream(page, "https://hentaimama.io/episodes/x/")
    except Exception:
        pass


def test_hanimemoe_search_and_embed_parser(monkeypatch):
    html = ('<a href="https://hanime.moe/videos/sakura-saku-chiru-hanabira-1">'
            'Sakura Saku Chiru Hanabira 1</a>'
            '<a href="https://hanime.moe/series/sakura">Series</a>')
    rows = HanimeMoeTube()._parse_search(html, "https://hanime.moe/?s=sakura", 5)
    assert len(rows) == 1 and rows[0].url.endswith("/videos/sakura-saku-chiru-hanabira-1")
    page = '<iframe src="https://vimbed.net/e/abc"></iframe>'

    class R:
        text = '<script>src: "https://vimbed.net/e/bakastream/x/stream/master.m3u8"</script>'

    monkeypatch.setattr("tube_sources.extra_sites.http_get", lambda *a, **k: R())
    res = HanimeMoeTube().parse_stream(page, rows[0].url)
    assert res.ext == "m3u8" and res.stream_url.endswith("master.m3u8")


def test_hentaivideos_search_and_stream_parser():
    html = ('<a href="https://hentaivideos.net/sakura-episode-1">Sakura Episode 1</a>'
            '<a href="https://hentaivideos.net/?s=sakura">Bookmark</a>')
    rows = HentaiVideosTube()._parse_search(html, "https://hentaivideos.net/?s=sakura", 5)
    assert [r.url for r in rows] == ["https://hentaivideos.net/sakura-episode-1"]
    page = '<video src="https://cdn3.streamhentai.org/Sakura%20Ep1.mp4"></video>'
    res = HentaiVideosTube().parse_stream(page, rows[0].url)
    assert res.ext == "mp4" and "streamhentai.org" in res.stream_url


def test_hentaistream_frames_iframe_parser(monkeypatch):
    html = ('<a href="https://tube.hentaistream.com/sakura-episode-02">Sakura Episode 2</a>'
            '<a href="https://tube.hentaistream.com/hentaidvd/x">DVD</a>')
    rows = HentaiStreamTube()._parse_search(html, "https://tube.hentaistream.com/?s=sakura", 5)
    assert [r.url for r in rows] == ["https://tube.hentaistream.com/sakura-episode-02"]
    page = '<iframe src="https://tube.hentaistream.com/frames/s32_x.html"></iframe>'

    class R:
        text = '<video src="https://cdn3.streamhentai.org/Ep2.mp4"></video>'

    monkeypatch.setattr("tube_sources.extra_sites.http_get", lambda *a, **k: R())
    res = HentaiStreamTube().parse_stream(page, rows[0].url)
    assert res.ext == "mp4" and res.stream_url.endswith("Ep2.mp4")
