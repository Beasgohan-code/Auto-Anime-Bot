"""SSRF-safe URL validation (security phase).

``assert_public_url`` must reject private/loopback/link-local/metadata
destinations, credential-embedded URLs and non-http schemes; the
arena fetch layer must refuse unsafe URLs and unsafe redirect hops.
"""
import socket

import pytest

from anime_sources import urlsafe


# ------------------------------------------------------------------ shape
def test_accepts_public_https():
    assert urlsafe.assert_public_url("https://example.com/page") == "https://example.com/page"


def test_rejects_non_http_schemes():
    for url in ("ftp://example.com/x", "file:///etc/passwd", "gopher://x"):
        with pytest.raises(urlsafe.UnsafeUrlError):
            urlsafe.assert_public_url(url)


def test_rejects_credentials_in_url():
    with pytest.raises(urlsafe.UnsafeUrlError, match="credentials"):
        urlsafe.assert_public_url("https://user:pass@example.com/")


def test_rejects_malformed_and_empty():
    with pytest.raises(urlsafe.UnsafeUrlError):
        urlsafe.assert_public_url("")
    with pytest.raises(urlsafe.UnsafeUrlError):
        urlsafe.assert_public_url(None)
    with pytest.raises(urlsafe.UnsafeUrlError):
        urlsafe.assert_public_url("https://")


# ------------------------------------------------------------------ IP literals
@pytest.mark.parametrize("host", [
    "127.0.0.1", "10.0.0.5", "192.168.1.1", "172.16.0.9", "172.31.255.1",
    "169.254.169.254", "0.0.0.0", "100.64.1.1", "::1", "fd00::1", "fe80::1",
    "224.0.0.1",
])
def test_rejects_private_and_reserved_ip_literals(host):
    with pytest.raises(urlsafe.UnsafeUrlError):
        urlsafe.assert_public_url(f"https://{host}/")


def test_accepts_public_ip_literal():
    assert urlsafe.assert_public_url("https://93.184.216.34/")  # is_global


# ------------------------------------------------------------------ names
def test_rejects_localhost_style_names_without_dns():
    for url in ("http://localhost/", "http://api.localhost/",
                "http://db.local/", "http://svc.internal/",
                "http://x.home.arpa/"):
        with pytest.raises(urlsafe.UnsafeUrlError):
            urlsafe.assert_public_url(url)


def test_dns_resolution_must_be_public(monkeypatch):
    def fake_getaddrinfo(host, *a, **kw):
        if host == "rebind.example":
            return [(socket.AF_INET, None, None, "", ("10.0.0.8", 0))]
        return [(socket.AF_INET, None, None, "", ("93.184.216.34", 0))]

    monkeypatch.setattr(urlsafe.socket, "getaddrinfo", fake_getaddrinfo)
    assert urlsafe.assert_public_url("https://ok.example/")
    with pytest.raises(urlsafe.UnsafeUrlError, match="not resolve to a public"):
        urlsafe.assert_public_url("https://rebind.example/")


def test_unresolvable_host_rejected(monkeypatch):
    def fail(*a, **kw):
        raise socket.gaierror("nx")

    monkeypatch.setattr(urlsafe.socket, "getaddrinfo", fail)
    with pytest.raises(urlsafe.UnsafeUrlError):
        urlsafe.assert_public_url("https://gone.example/")


# ------------------------------------------------------------------ redirects
class FakeResp:
    def __init__(self, status=200, location="", url="https://start.example/"):
        self.status_code = status
        self.url = url
        self.headers = {"Location": location} if location else {}
        self.hop = url


def test_follow_redirects_blocks_private_hop(monkeypatch):
    hops = []

    def hop_fn(url):
        hops.append(url)
        if len(hops) == 1:
            return FakeResp(302, "http://169.254.169.254/latest/meta-data/")
        return FakeResp(200)

    monkeypatch.setattr(urlsafe.socket, "getaddrinfo", fail_no_dns)
    with pytest.raises(urlsafe.UnsafeUrlError):
        urlsafe.follow_redirects("https://start.example/", hop_fn)
    assert len(hops) == 1, "the private hop must never be requested"


def fail_no_dns(*a, **kw):
    # literal IPs are checked without DNS; nothing here should resolve
    raise AssertionError("DNS should not be needed for literal checks")


def test_follow_redirects_allows_public_chain(monkeypatch):
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda host, *a, **kw: [(socket.AF_INET, None, None, "", ("93.184.216.34", 0))])
    hops = []

    def hop_fn(url):
        hops.append(url)
        if len(hops) == 1:
            return FakeResp(302, "https://cdn.example/v/1", url="https://start.example/")
        if len(hops) == 2:
            return FakeResp(302, "/final.m3u8", url="https://cdn.example/v/1")
        return FakeResp(200, url=url)

    resp = urlsafe.follow_redirects("https://start.example/", hop_fn)
    assert resp is not None and resp.hop == "https://cdn.example/final.m3u8"
    assert len(hops) == 3


def test_follow_redirects_caps_hops(monkeypatch):
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda host, *a, **kw: [(socket.AF_INET, None, None, "", ("93.184.216.34", 0))])
    calls = {"n": 0}

    def hop_fn(url):
        calls["n"] += 1
        return FakeResp(302, "https://cdn.example/loop", url=url)

    resp = urlsafe.follow_redirects("https://start.example/", hop_fn)
    assert resp is None
    assert calls["n"] == urlsafe.MAX_REDIRECT_HOPS + 1


# ------------------------------------------------------------------ wiring
def test_arena_request_refuses_private_url(monkeypatch):
    from anime_sources import arena_sites

    called = []

    def no_session(*a, **kw):
        called.append(a)
        raise AssertionError("no request may be issued to a private host")

    monkeypatch.setattr(arena_sites, "_session", no_session)
    resp = arena_sites._get("http://127.0.0.1:8080/admin")
    assert resp is None
    assert not called


def test_arena_request_blocks_redirect_to_private(monkeypatch):
    from anime_sources import arena_sites

    calls = []

    class FakeSession:
        def get(self, url, **kw):
            calls.append(url)
            assert kw.get("allow_redirects") is False, "redirects must be manual"
            if len(calls) == 1:
                return FakeResp(302, "http://10.0.0.9/steal", url=url)
            return FakeResp(200)

    monkeypatch.setattr(arena_sites, "_session", lambda: FakeSession())
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda host, *a, **kw: [(socket.AF_INET, None, None, "", ("93.184.216.34", 0))])
    resp = arena_sites._get("https://public.example/")
    assert resp is None
    assert len(calls) == 1, "the private redirect hop must not be fetched"


def test_arena_request_follows_public_redirects(monkeypatch):
    from anime_sources import arena_sites

    calls = []

    class FakeSession:
        def get(self, url, **kw):
            calls.append(url)
            if len(calls) == 1:
                return FakeResp(302, "https://cdn.example/real", url=url)
            return FakeResp(200, url=url)

    monkeypatch.setattr(arena_sites, "_session", lambda: FakeSession())
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda host, *a, **kw: [(socket.AF_INET, None, None, "", ("93.184.216.34", 0))])
    resp = arena_sites._get("https://public.example/")
    assert resp is not None and resp.status_code == 200
    assert len(calls) == 2


def test_manga_page_download_refuses_private_host(monkeypatch):
    from autoanime.services import manga as manga_service

    class FakeClient:
        async def get(self, url, **kw):
            raise AssertionError("no fetch may reach a private host")

    import contextlib

    @contextlib.asynccontextmanager
    async def sem():
        yield

    res = manga_service._download_image.__wrapped__ if hasattr(
        manga_service._download_image, "__wrapped__") else manga_service._download_image

    import asyncio
    async def scenario():
        return await res(FakeClient(), "http://127.0.0.1:9/x.jpg", sem())

    assert asyncio.run(scenario()) is None
