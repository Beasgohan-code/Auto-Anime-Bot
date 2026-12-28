"""Stream-downloader URL guard (security phase).

The direct-HTTP media engines (http/curl_cffi) must refuse private
destinations and must follow redirects manually so every hop is
validated — a compromised site must not be able to 302 the downloader
at loopback / link-local / metadata endpoints.
"""
import queue
from urllib.parse import urljoin

import pytest

from autoanime.services import engines
from anime_sources import urlsafe

PUBLIC_IP = "93.184.216.34"


class FakeCurlResp:
    def __init__(self, status, location="", url=""):
        self.status_code = status
        self.url = url
        self.headers = {"location": location} if location else {}

    def iter_content(self, n):
        yield b"hello"


class FakeCurlSession:
    calls = []

    def get(self, url, **kw):
        FakeCurlSession.calls.append((url, kw.get("allow_redirects"), kw.get("impersonate")))
        assert kw.get("allow_redirects") is False, "redirects must be manual"
        if len(FakeCurlSession.calls) == 1:
            return FakeCurlResp(302, "https://cdn.example/file", url=url)
        return FakeCurlResp(200, url=url)

    def close(self):
        pass


class FakeHttpxResp:
    def __init__(self, status, location="", url=""):
        self.status_code = status
        self.url = url
        self.headers = {"location": location} if location else {}

    def iter_bytes(self, n):
        yield b"hello"


class FakeHttpxClient:
    calls = []

    def __init__(self, **kw):
        assert kw.get("follow_redirects") is False, "redirects must be manual"

    def build_request(self, method, url, headers=None):
        return url

    def send(self, req, stream=True):
        FakeHttpxClient.calls.append(req)
        if len(FakeHttpxClient.calls) == 1:
            return FakeHttpxResp(302, FakeHttpxClient.loc, url=req)
        return FakeHttpxResp(200, url=req)

    def close(self):
        pass


def _run_download(url, use_curl=True):
    q = queue.Queue()
    return engines._download_streaming(
        url, None, {}, q, 0, use_curl=use_curl)


def test_curl_refuses_private_start(monkeypatch, tmp_path):
    calls = []

    def boom(*a, **kw):
        calls.append(a)
        raise AssertionError("no connection may be made to a private host")

    import curl_cffi
    from curl_cffi import requests as creq
    monkeypatch.setattr(creq, "Session", boom)
    monkeypatch.setattr(creq, "get", boom)
    dest = tmp_path / "v.mp4"
    with pytest.raises(RuntimeError, match="not public|connect failed"):
        engines._download_streaming("http://169.254.169.254/latest/meta-data/",
                                    dest, {}, queue.Queue(), 0, use_curl=True)
    assert not calls


def test_curl_blocks_redirect_to_private(monkeypatch, tmp_path):
    from curl_cffi import requests as creq
    monkeypatch.setattr(creq, "Session", FakeCurlSession)
    FakeCurlSession.calls = []
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda h, *a, **kw: [(2, None, None, "", (PUBLIC_IP, 0))])

    def two_hop(target, **kw):
        FakeCurlSession.calls.append((target, kw.get("allow_redirects"), kw.get("impersonate")))
        assert kw.get("allow_redirects") is False
        if len(FakeCurlSession.calls) == 1:
            return FakeCurlResp(302, "http://10.0.0.9/steal", url=target)
        return FakeCurlResp(200, url=target)

    monkeypatch.setattr(FakeCurlSession, "get", staticmethod(two_hop))
    dest = tmp_path / "v.mp4"
    with pytest.raises(RuntimeError, match="not public"):
        engines._download_streaming("https://public.example/v.mp4",
                                    dest, {}, queue.Queue(), 0, use_curl=True)
    assert len(FakeCurlSession.calls) == 1, "the private hop must not be fetched"


def test_curl_follows_public_redirects_and_downloads(monkeypatch, tmp_path):
    from curl_cffi import requests as creq
    monkeypatch.setattr(creq, "Session", FakeCurlSession)
    FakeCurlSession.calls = []
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda h, *a, **kw: [(2, None, None, "", (PUBLIC_IP, 0))])
    dest = tmp_path / "v.mp4"
    res = engines._download_streaming("https://public.example/v.mp4",
                                      dest, {}, queue.Queue(), 0, use_curl=True)
    assert res["path"] == str(dest)
    assert dest.read_bytes() == b"hello"
    assert len(FakeCurlSession.calls) == 2, "one redirect hop then the file"
    assert FakeCurlSession.calls[1][0] == "https://cdn.example/file", \
        "Location must be resolved against the previous hop"


def test_httpx_blocks_redirect_to_private(monkeypatch, tmp_path):
    import httpx
    monkeypatch.setattr(httpx, "Client", FakeHttpxClient)
    FakeHttpxClient.calls = []
    FakeHttpxClient.loc = "http://127.0.0.1:6379/"
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda h, *a, **kw: [(2, None, None, "", (PUBLIC_IP, 0))])
    dest = tmp_path / "v.mp4"
    with pytest.raises(RuntimeError, match="not public"):
        engines._download_streaming("https://public.example/v.mp4",
                                    dest, {}, queue.Queue(), 0, use_curl=False)
    assert len(FakeHttpxClient.calls) == 1


def test_httpx_follows_public_redirects_and_downloads(monkeypatch, tmp_path):
    import httpx
    monkeypatch.setattr(httpx, "Client", FakeHttpxClient)
    FakeHttpxClient.calls = []
    FakeHttpxClient.loc = "https://cdn.example/file"
    monkeypatch.setattr(urlsafe.socket, "getaddrinfo",
                        lambda h, *a, **kw: [(2, None, None, "", (PUBLIC_IP, 0))])
    dest = tmp_path / "v.mp4"
    res = engines._download_streaming("https://public.example/v.mp4",
                                      dest, {}, queue.Queue(), 0, use_curl=False)
    assert res["path"] == str(dest)
    assert FakeHttpxClient.calls[-1] == "https://cdn.example/file"
