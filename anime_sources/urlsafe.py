"""SSRF-safe URL validation for every outbound fetch.

``assert_public_url`` rejects anything that is not a well-formed
http(s) URL pointing at a genuinely public host: no credentials in the
URL, no private/loopback/link-local/reserved IP literals, no
localhost-style names, and every address the hostname resolves to must
be public (blocks a configured site or a redirect from pointing the bot
at cloud-metadata endpoints or internal services).

Known limitation (documented in SECURITY_AUDIT.md): the resolve-and-
connect race (DNS rebinding between validation and connection) is not
fully closed — closing it requires pinning the resolved IP onto the
connection, which the requests transport does not expose. Validation
happens before every request AND before every redirect hop, which
removes the practical vectors for a static configuration.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit, urljoin

import logging

log = logging.getLogger("anime_sources.urlsafe")

FORBIDDEN_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")
MAX_REDIRECT_HOPS = 5


class UnsafeUrlError(ValueError):
    """The URL fails public-destination validation."""


def _host_is_public(host: str) -> bool:
    """True when the host (literal or resolved) is a public address."""
    if not host:
        return False
    # literal IP (v4 or v6)
    try:
        addr = ipaddress.ip_address(host)
        return addr.is_global and not addr.is_multicast
    except ValueError:
        pass
    lowered = host.lower().rstrip(".")
    if lowered == "localhost" or lowered.endswith(FORBIDDEN_HOST_SUFFIXES):
        return False
    return True  # a name — the resolver check decides


def _resolve_host_public(host: str) -> bool:
    """Every address the hostname resolves to must be public."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        log.debug("resolve failed for %s: %s", host, exc)
        return False
    except OSError:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return False
        if not ip.is_global or ip.is_multicast:
            return False
    return True


def is_public_http_url(url: object) -> bool:
    """Shape + destination check WITHOUT DNS (cheap, for pre-filters)."""
    if not isinstance(url, str) or not url.strip():
        return False
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    if parts.username or parts.password:
        return False
    host = parts.hostname or ""
    return _host_is_public(host)


def assert_public_url(url: object) -> str:
    """Full validation: shape, destination, DNS resolution.

    Returns the cleaned URL string. Raises ``UnsafeUrlError`` otherwise.
    """
    if not isinstance(url, str) or not url.strip():
        raise UnsafeUrlError("empty URL")
    try:
        parts = urlsplit(url.strip())
    except ValueError as exc:
        raise UnsafeUrlError(f"malformed URL: {exc}") from exc
    if parts.scheme not in ("http", "https"):
        raise UnsafeUrlError(f"scheme not allowed: {parts.scheme!r}")
    if not parts.netloc:
        raise UnsafeUrlError("no host")
    if parts.username or parts.password:
        raise UnsafeUrlError("credentials in URL are not allowed")
    host = parts.hostname or ""
    if not _host_is_public(host):
        raise UnsafeUrlError(f"host is not public: {host!r}")
    if not _host_is_public(host) or not _resolve_host_public(host):
        raise UnsafeUrlError(f"host does not resolve to a public address: {host!r}")
    return url.strip()


def follow_redirects(start_url: str, hop_fn) -> object | None:
    """Follow redirect hops through ``hop_fn(url)``, validating each one.

    ``hop_fn(url)`` performs ONE request with redirects disabled and
    returns the response object. Redirect chains longer than
    ``MAX_REDIRECT_HOPS`` or hops to non-public destinations stop the
    chain (the caller receives the last valid response or None).
    """
    url = start_url
    resp = hop_fn(url)
    for _ in range(MAX_REDIRECT_HOPS):
        if resp is None:
            return None
        status = getattr(resp, "status_code", 0)
        if status not in (301, 302, 303, 307, 308):
            return resp
        location = ""
        try:
            location = resp.headers.get("Location") or ""
        except Exception:  # noqa: BLE001
            return resp
        if not location:
            return resp
        next_url = urljoin(getattr(resp, "url", "") or url, location)
        assert_public_url(next_url)  # unsafe hop -> UnsafeUrlError (caller must NOT retry)
        resp = hop_fn(next_url)
    log.warning("redirect chain exceeded %d hops, stopped", MAX_REDIRECT_HOPS)
    return None
