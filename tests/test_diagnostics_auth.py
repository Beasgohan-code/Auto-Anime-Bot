"""Diagnostics auth (audit A5).

``/health``, ``/ready`` and ``/selftest`` used to serve their full
snapshots (components, runtime resources, app internals, boot self-test
detail) to anyone.  They now serve a REDACTED summary to anonymous
callers — the same status codes, so uptime monitors keep working — and
the full snapshot only with a valid ``DIAGNOSTICS_TOKEN`` (Bearer
header or ``?token=``).  A *wrong* token is a 401 so the operator
notices.  ``/live`` ``/ping`` ``/`` stay public/minimal, and request
logging must never echo the token.
"""
import json
import urllib.error
import urllib.request

import pytest

from autoanime.services import keepalive


@pytest.fixture
def server():
    keepalive._selftest_payload = None
    srv = keepalive.start_server(host="127.0.0.1", port=0)
    keepalive.set_ready(True)
    keepalive.beat({"db": True})
    keepalive.set_selftest({"sites_loaded": 96, "engines_loaded": 5,
                            "db_ready": True})
    yield srv, srv.server_address[1]
    keepalive.stop_server(srv)
    keepalive._selftest_payload = None


def _get(url, headers=None):
    """(status, payload) — JSON responses are parsed; other bodies come
    back as text (anonymous /selftest serves HTML)."""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            status, ctype, body = r.status, (r.headers.get("Content-Type") or "").lower(), r.read()
    except urllib.error.HTTPError as exc:
        status, ctype, body = exc.code, (exc.headers.get("Content-Type") or "").lower(), exc.read() or b"{}"
    if "json" in ctype:
        return status, json.loads(body)
    return status, body.decode("utf-8", "replace")


def test_health_without_token_is_redacted(server, monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_TOKEN", "sekrit")
    _, port = server
    status, payload = _get(f"http://127.0.0.1:{port}/health")
    assert status == 200 and payload["ok"] is True and payload["status"] == "ok"
    for secret_key in ("components", "resources", "app", "keepalive", "watchdog"):
        assert secret_key not in payload, f"full /health must not leak {secret_key} anonymously"


def test_health_with_bearer_token_is_full(server, monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_TOKEN", "sekrit")
    _, port = server
    status, payload = _get(f"http://127.0.0.1:{port}/health",
                           {"Authorization": "Bearer sekrit"})
    assert status == 200
    for key in ("components", "resources", "app", "keepalive"):
        assert key in payload


def test_health_with_query_token_is_full(server, monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_TOKEN", "sekrit")
    _, port = server
    status, payload = _get(f"http://127.0.0.1:{port}/health?token=sekrit")
    assert status == 200 and "resources" in payload


def test_wrong_token_is_401(server, monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_TOKEN", "sekrit")
    _, port = server
    status, _ = _get(f"http://127.0.0.1:{port}/health",
                     {"Authorization": "Bearer nope"})
    assert status == 401, "a presented-but-wrong token must fail loudly"


def test_ready_and_selftest_follow_the_same_gate(server, monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_TOKEN", "t")
    _, port = server
    status, ready = _get(f"http://127.0.0.1:{port}/ready")
    assert status == 200 and ready["ready"] is True and "components" not in ready
    status, st = _get(f"http://127.0.0.1:{port}/selftest")
    assert status == 200 and isinstance(st, str)
    assert "sites_loaded" not in st, "selftest detail requires the token"
    status, st = _get(f"http://127.0.0.1:{port}/selftest?format=json&token=t")
    assert status == 200 and st.get("sites_loaded") == 96


def test_no_token_configured_still_redacts(server, monkeypatch):
    monkeypatch.delenv("DIAGNOSTICS_TOKEN", raising=False)
    _, port = server
    status, payload = _get(f"http://127.0.0.1:{port}/health")
    assert status == 200 and "app" not in payload, \
        "without a configured token the default is the redacted summary"


def test_public_endpoints_unchanged(server, monkeypatch):
    monkeypatch.delenv("DIAGNOSTICS_TOKEN", raising=False)
    _, port = server
    status, live = _get(f"http://127.0.0.1:{port}/live")
    assert status == 200 and live["status"] == "live"
    status, _ = _get(f"http://127.0.0.1:{port}/ping")
    assert status == 200
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
        assert r.status == 200 and b"running" in r.read()


def test_unhealthy_status_survives_redaction(server):
    _, port = server
    keepalive.set_ready(False)
    try:
        status, payload = _get(f"http://127.0.0.1:{port}/health")
        assert status == 503, "monitors must still see the failure status"
        assert payload["status"] == "starting" and "components" not in payload
    finally:
        keepalive.set_ready(True)


def test_request_log_never_echoes_the_token(server, monkeypatch):
    monkeypatch.setenv("DIAGNOSTICS_TOKEN", "sekrit")
    _, port = server
    logged = []

    orig = keepalive.log.debug

    def capture(fmt, *args, **kw):
        logged.append(fmt % args if args else fmt)

    monkeypatch.setattr(keepalive.log, "debug", capture)
    status, _ = _get(f"http://127.0.0.1:{port}/health?token=sekrit")
    assert status == 200
    assert logged, "the request should have been logged"
    assert all("sekrit" not in line for line in logged), \
        "the diagnostics token must never reach the logs"
    # and the redactor itself, for the raw request line
    line = keepalive._redact_query('"GET /health?token=sekrit HTTP/1.1" 200 -')
    assert "sekrit" not in line and "token=[redacted]" in line
