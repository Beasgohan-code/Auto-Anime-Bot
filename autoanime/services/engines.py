"""Download engine layer with fallback order and per-engine health stats.

Engines (best first, per source kind):
    ffmpeg_hls  — FFmpeg muxer for HLS (m3u8) and broken streams
    ytdlp       — yt-dlp extractor (pages, HLS, generic)
    aria2_rpc   — aria2 daemon over JSON-RPC (split connections)
    aria2_cli   — aria2c command line (split connections)
    curl_cffi   — curl_cffi with Chrome impersonation
    http        — plain HTTP stream with Range resume

Every attempt updates the engine stats.  The first engine that produces a
file wins; the rest are skipped.  The winner is logged, emitted on the
progress queue as {"engine": name, "status": ...} and returned in the result.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import sys
import subprocess
import threading
import time
from urllib.parse import urljoin
import uuid
from pathlib import Path

import config

log = logging.getLogger("autoanime.engines")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

ENGINE_LABELS = {
    "ytdlp": "yt-dlp",
    "aria2_rpc": "aria2 RPC",
    "aria2_cli": "aria2 CLI",
    "curl_cffi": "curl_cffi (Chrome)",
    "http": "HTTP range stream",
    "ffmpeg_hls": "FFmpeg HLS",
    "you_get": "you-get",
    "wget2": "Wget2",
    "axel": "Axel",
    "nm3u8dlre": "N_m3u8DL-RE",
}
ENGINE_NAMES = list(ENGINE_LABELS)
_SAMPLE_OK = ("ytdlp", "ffmpeg_hls", "curl_cffi", "http")  # engines that can stop early

_lock = threading.Lock()
_STATE: dict = {
    "engines": {name: {"success": 0, "failure": 0, "last_error": "", "last_win": ""} for name in ENGINE_NAMES},
    "last_win": "",
    "wins": {},          # engine -> times it won
}


_ACTIVE_PROCS: set = set()          # untagged/legacy processes
_JOB_PROCS: dict[str, set] = {}     # job_id -> processes owned by that job


def _kill_proc(proc) -> None:
    try:
        proc.terminate()
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


def register_process(proc, job_id: str | None = None) -> None:
    """Track a subprocess so it can be cancelled by job (see terminate_job)."""
    try:
        if job_id:
            _JOB_PROCS.setdefault(str(job_id), set()).add(proc)
        else:
            _ACTIVE_PROCS.add(proc)
    except Exception:  # noqa: BLE001
        pass


def unregister_process(proc, job_id: str | None = None) -> None:
    try:
        _ACTIVE_PROCS.discard(proc)
        for procs in _JOB_PROCS.values():
            procs.discard(proc)
        for key in [k for k, v in _JOB_PROCS.items() if not v]:
            del _JOB_PROCS[key]
    except Exception:  # noqa: BLE001
        pass


def terminate_job(job_id: str) -> int:
    """Terminate ONLY the processes registered for this job.

    Cancelling one job must never stop another job's download or encoding
    process — this is the cancellation primitive the job manager uses.
    """
    procs = _JOB_PROCS.pop(str(job_id), set())
    for proc in list(procs):
        _kill_proc(proc)
    return len(procs)


def terminate_all() -> int:
    """Owner-only / shutdown path: kill every tracked process."""
    count = 0
    for procs in list(_JOB_PROCS.values()):
        for proc in list(procs):
            _kill_proc(proc)
            count += 1
    _JOB_PROCS.clear()
    for proc in list(_ACTIVE_PROCS):
        _kill_proc(proc)
        count += 1
    _ACTIVE_PROCS.clear()
    return count


class EngineError(RuntimeError):
    """Every engine in the fallback order failed."""


class EngineUnavailable(RuntimeError):
    """The engine cannot run here (missing binary or config)."""


# --------------------------------------------------------------------------- stats
def reset_stats() -> None:
    with _lock:
        for name in ENGINE_NAMES:
            _STATE["engines"][name] = {"success": 0, "failure": 0, "last_error": "", "last_win": ""}
        _STATE["last_win"] = ""
        _STATE["wins"] = {}


def record(engine: str, ok: bool, error: str = "") -> None:
    with _lock:
        st = _STATE["engines"].setdefault(
            engine, {"success": 0, "failure": 0, "last_error": "", "last_win": ""})
        if ok:
            st["success"] += 1
            st["last_win"] = time.strftime("%Y-%m-%d %H:%M:%S")
            _STATE["last_win"] = engine
            _STATE["wins"][engine] = _STATE["wins"].get(engine, 0) + 1
        else:
            st["failure"] += 1
            st["last_error"] = str(error or "")[:200]


def stats() -> dict:
    with _lock:
        return {
            "engines": copy.deepcopy(_STATE["engines"]),
            "last_win": _STATE["last_win"],
            "wins": dict(_STATE["wins"]),
        }


def availability() -> dict[str, tuple[bool, str]]:
    """Engine -> (usable here, short detail)."""
    out: dict[str, tuple[bool, str]] = {}
    try:
        import yt_dlp
        ver = getattr(getattr(yt_dlp, "version", None), "__version__", "?")
        out["ytdlp"] = (True, f"v{ver}")
    except Exception as exc:  # noqa: BLE001
        out["ytdlp"] = (False, f"not installed: {exc}")
    aria2 = shutil.which(config.ARIA2C) or shutil.which("aria2c")
    out["aria2_cli"] = (bool(aria2), str(aria2) if aria2 else "aria2c not found")
    out["aria2_rpc"] = (bool(config.ARIA2_RPC), config.ARIA2_RPC or "ARIA2_RPC not set")
    try:
        import curl_cffi
        out["curl_cffi"] = (True, f"v{getattr(curl_cffi, '__version__', '?')}")
    except Exception as exc:  # noqa: BLE001
        out["curl_cffi"] = (False, f"not installed: {exc}")
    out["http"] = (True, "httpx")
    ff = shutil.which(config.FFMPEG) or shutil.which("ffmpeg")
    out["ffmpeg_hls"] = (bool(ff), str(ff) if ff else "ffmpeg not found")
    try:
        import you_get  # noqa: F401
        out["you_get"] = (True, "python module")
    except Exception as exc:  # noqa: BLE001
        yg = shutil.which("you-get")
        out["you_get"] = (bool(yg), str(yg) if yg else f"not installed: {exc}")
    w2 = shutil.which("wget2")
    out["wget2"] = (bool(w2), str(w2) if w2 else "wget2 not found")
    ax = shutil.which("axel")
    out["axel"] = (bool(ax), str(ax) if ax else "axel not found")
    nm = shutil.which("N_m3u8DL-RE") or shutil.which("N_m3u8DL-RE.exe")
    out["nm3u8dlre"] = (bool(nm), str(nm) if nm else "N_m3u8DL-RE not found")
    return out


# --------------------------------------------------------------------------- order
def is_direct_media(url: str) -> bool:
    path = re.split(r"[?#]", str(url or ""), 1)[0].lower()
    return path.endswith((".mp4", ".mkv", ".webm", ".m4v", ".mov", ".ts", ".flv", ".avi", ".m4a", ".mp3"))


def is_hls(url: str) -> bool:
    low = str(url or "").lower()
    return ".m3u8" in low or "m3u8" in low.split("?", 1)[0]


def order_for(url: str, *, kind: str = "auto", max_bytes: int = 0) -> list[str]:
    """Best engine order for this URL (before availability filtering).

    yt-dlp is intentionally LAST in every branch: direct engines are faster
    and resume better, so yt-dlp is the universal fallback for pages and
    hosts the dedicated engines cannot handle.
    """
    if kind == "tube_page":
        order = ["you_get", "ffmpeg_hls", "curl_cffi", "http", "wget2", "axel", "aria2_rpc", "aria2_cli", "nm3u8dlre", "ytdlp"]
    elif is_hls(url):
        order = ["ffmpeg_hls", "nm3u8dlre", "you_get", "curl_cffi", "http", "wget2", "axel", "aria2_rpc", "aria2_cli", "ytdlp"]
    elif is_direct_media(url) or kind in ("anime", "direct", "tube"):
        order = ["aria2_rpc", "aria2_cli", "curl_cffi", "http", "wget2", "axel", "you_get", "ffmpeg_hls", "nm3u8dlre", "ytdlp"]
    else:
        order = ["you_get", "aria2_rpc", "aria2_cli", "curl_cffi", "http", "wget2", "axel", "ffmpeg_hls", "nm3u8dlre", "ytdlp"]
    if max_bytes:
        order = [e for e in order if e in _SAMPLE_OK]
    override = (config.DOWNLOAD_ENGINES or "").strip()
    if override:
        wanted = [e.strip().lower() for e in override.split(",") if e.strip()]
        wanted = [e for e in wanted if e in ENGINE_LABELS]
        if wanted:
            order = wanted + [e for e in order if e not in wanted]
    # absolute invariant: yt-dlp is always the final fallback
    if "ytdlp" in order and order[-1] != "ytdlp":
        order = [e for e in order if e != "ytdlp"] + ["ytdlp"]
    return order


def guess_ext(url: str, default: str = ".mp4") -> str:
    path = re.split(r"[?#]", str(url or ""), 1)[0].lower()
    for ext in (".mp4", ".mkv", ".webm", ".m4v", ".mov", ".ts", ".flv", ".avi"):
        if path.endswith(ext):
            return ext
    return default if not is_hls(url) else ".mkv"


def _put(progress_q, ev: dict) -> None:
    if progress_q is None:
        return
    try:
        progress_q.put(ev)
    except Exception:  # noqa: BLE001
        pass


_CURL_CFFI_OK: bool | None = None


def curl_cffi_available() -> bool:
    """True when curl_cffi is importable (Chrome TLS impersonation).

    Cached — the check runs on every engine attempt and the import result
    cannot change while the process lives.
    """
    global _CURL_CFFI_OK
    if _CURL_CFFI_OK is None:
        try:
            import curl_cffi  # noqa: F401
            _CURL_CFFI_OK = True
        except Exception:  # noqa: BLE001
            _CURL_CFFI_OK = False
    return _CURL_CFFI_OK


def _fmt_bytes(n: float) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


# --------------------------------------------------------------------------- HTTP stream (range resume)
def urlsafe_max_hops() -> int:
    from anime_sources.urlsafe import MAX_REDIRECT_HOPS
    return MAX_REDIRECT_HOPS


def _download_streaming(url: str, dest: Path, headers: dict, progress_q, max_bytes: int,
                        *, use_curl: bool) -> dict:
    part = dest.with_name(dest.name + ".part")
    existing = part.stat().st_size if part.exists() else 0
    req_headers = {"User-Agent": UA}
    req_headers.update({k: v for k, v in (headers or {}).items() if v})
    if existing > 0:
        req_headers["Range"] = f"bytes={existing}-"
    started = time.time()
    try:
        # SSRF guard: the start URL and EVERY redirect hop must be public —
        # stream URLs come from site-adapter HTML, so a compromised site
        # must not be able to 302 the downloader at internal endpoints
        from anime_sources.urlsafe import assert_public_url
        assert_public_url(url)
        if use_curl:
            from curl_cffi import requests as creq
            session = creq.Session()
            resp = None
            target = url
            for _hop in range(urlsafe_max_hops() + 1):
                resp = session.get(target, headers=req_headers, impersonate="chrome",
                                   stream=True, timeout=40, allow_redirects=False)
                if resp.status_code not in (301, 302, 303, 307, 308):
                    break
                loc = resp.headers.get("location") or ""
                if not loc:
                    break
                target = urljoin(getattr(resp, "url", "") or target, loc)
                assert_public_url(target)  # private hop -> RuntimeError (below)
            status, resp_headers, chunks = resp.status_code, resp.headers, resp.iter_content(65536)
        else:
            import httpx
            client = httpx.Client(follow_redirects=False, timeout=40.0)
            target = url
            for _hop in range(urlsafe_max_hops() + 1):
                req = client.build_request("GET", target, headers=req_headers)
                resp = client.send(req, stream=True)
                if resp.status_code not in (301, 302, 303, 307, 308):
                    break
                loc = resp.headers.get("location") or ""
                if not loc:
                    break
                target = urljoin(getattr(resp, "url", "") or target, loc)
                assert_public_url(target)
            status, resp_headers = resp.status_code, resp.headers
            chunks = resp.iter_bytes(65536)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"connect failed: {exc}") from exc

    try:
        if status == 416 and existing > 0:  # range past the end: file already complete
            if part.exists():
                os.replace(part, dest)
                return {"path": str(dest), "bytes": dest.stat().st_size}
            raise RuntimeError("HTTP 416 and no partial file")
        if status not in (200, 206):
            raise RuntimeError(f"HTTP {status}")
        resumed = status == 206 and existing > 0
        if not resumed:
            existing = 0
        total = 0
        try:
            total = int(resp_headers.get("content-length") or 0) + existing
        except (TypeError, ValueError):
            total = 0
        mode = "ab" if resumed else "wb"
        done = existing
        last_emit = 0.0
        with open(part, mode) as fh:
            for chunk in chunks:
                if not chunk:
                    continue
                fh.write(chunk)
                done += len(chunk)
                now = time.time()
                if now - last_emit >= 0.5:
                    last_emit = now
                    pct = (done / total * 100.0) if total else 0.0
                    speed = done - existing
                    speed = speed / max(0.1, now - started)
                    _put(progress_q, {"percent": f"{pct:.1f}%", "speed": f"{_fmt_bytes(speed)}/s",
                                      "downloaded": _fmt_bytes(done), "total": _fmt_bytes(total) if total else "-"})
                if max_bytes and done >= max_bytes:
                    break
        if max_bytes and done >= max_bytes and (not total or done < total):
            _put(progress_q, {"finished": True, "filename": str(part), "percent": "100%"})
            return {"path": str(part), "bytes": done, "partial": True}
        if total and done < total:
            raise RuntimeError(f"stream ended early ({done}/{total} bytes)")
        os.replace(part, dest)
        return {"path": str(dest), "bytes": dest.stat().st_size}
    finally:
        try:
            close = getattr(resp, "close", None)
            if close:
                close()
            if not use_curl and "client" in locals():
                client.close()
            if use_curl and "session" in locals():
                session.close()
        except Exception:  # noqa: BLE001
            pass


def _engine_http(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    return _download_streaming(url, dest, headers, progress_q, max_bytes, use_curl=False)


def _engine_curl_cffi(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    return _download_streaming(url, dest, headers, progress_q, max_bytes, use_curl=True)


# --------------------------------------------------------------------------- aria2 CLI
def _engine_aria2_cli(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    binary = shutil.which(config.ARIA2C) or shutil.which("aria2c")
    if not binary:
        raise EngineUnavailable("aria2c not installed")
    if sample_secs or max_bytes:
        raise EngineUnavailable("aria2 cannot stop early")
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".aria2")
    all_headers = {"User-Agent": UA, **{k: v for k, v in (headers or {}).items() if v}}
    split = max(1, int(getattr(config, "ARIA2_MAX_CONN", 16) or 16))
    cmd = [
        binary, "--dir", str(dest.parent), "--out", dest.name,
        "--continue=true", "--auto-file-renaming=false", "--allow-overwrite=true",
        "--file-allocation=none", "--summary-interval=1", "--console-log-level=notice",
        "--download-result=hide", f"--split={split}", f"--max-connection-per-server={split}",
        "--min-split-size=1M", "--max-tries=2", "--timeout=30",
    ]
    for k, v in all_headers.items():
        cmd += ["--header", f"{k}: {v}"]
    cmd.append(url)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            errors="ignore", cwd=str(dest.parent))
    register_process(proc, job_id=kw.get("job_id"))
    tail: list[str] = []
    for line in proc.stdout or []:
        line = line.strip()
        if not line:
            continue
        tail.append(line)
        if len(tail) > 12:
            tail.pop(0)
        m = re.search(r"(\d+(?:\.\d+)?)%", line) or re.search(r"(\d+(?:\.\d+)?)%", line)
        if m:
            sp = re.search(r"([\d.]+[KMGT]?i?B/s)", line)
            _put(progress_q, {"percent": f"{m.group(1)}%", "speed": sp.group(1) if sp else ""})
    code = proc.wait()
    unregister_process(proc, job_id=kw.get("job_id"))
    produced = dest if dest.exists() else None
    if code != 0 or produced is None:
        if part.exists():
            try:
                part.unlink()
            except OSError:
                pass
        raise RuntimeError(f"aria2c exit {code}: " + " | ".join(tail[-3:])[:240])
    return {"path": str(produced), "bytes": produced.stat().st_size}


# --------------------------------------------------------------------------- aria2 JSON-RPC
def _rpc(rpc_url: str, method: str, params: list, timeout: float = 30.0):
    import httpx
    payload = {"jsonrpc": "2.0", "id": uuid.uuid4().hex, "method": method, "params": params}
    r = httpx.post(rpc_url, json=payload, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    if data.get("error"):
        raise RuntimeError(str(data["error"].get("message") or data["error"])[:200])
    return data.get("result")


def _engine_aria2_rpc(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    rpc_url = (config.ARIA2_RPC or "").strip()
    if not rpc_url:
        raise EngineUnavailable("ARIA2_RPC not set")
    if sample_secs or max_bytes:
        raise EngineUnavailable("aria2 RPC cannot stop early")
    dest.parent.mkdir(parents=True, exist_ok=True)
    token = [f"token:{config.ARIA2_SECRET}"] if config.ARIA2_SECRET else []
    all_headers = {"User-Agent": UA, **{k: v for k, v in (headers or {}).items() if v}}
    split = str(max(1, int(getattr(config, "ARIA2_MAX_CONN", 16) or 16)))
    options = {
        "dir": str(dest.parent), "out": dest.name, "continue": "true",
        "auto-file-renaming": "false", "allow-overwrite": "true",
        "split": split, "max-connection-per-server": split, "min-split-size": "1M",
        "header": [f"{k}: {v}" for k, v in all_headers.items()],
    }
    gid = _rpc(rpc_url, "aria2.addUri", [*token, [url], options])
    deadline = time.time() + max(60, int(getattr(config, "ENCODE_TIMEOUT", 3600) or 3600))
    last_emit = 0.0
    while time.time() < deadline:
        status = _rpc(rpc_url, "aria2.tellStatus",
                      [*token, gid, ["status", "completedLength", "totalLength", "errorMessage", "followedBy"]])
        if not isinstance(status, dict):
            raise RuntimeError("aria2 RPC returned no status")
        st = status.get("status")
        done = int(status.get("completedLength") or 0)
        total = int(status.get("totalLength") or 0)
        now = time.time()
        if now - last_emit >= 0.5:
            last_emit = now
            pct = (done / total * 100.0) if total else 0.0
            _put(progress_q, {"percent": f"{pct:.1f}%", "downloaded": _fmt_bytes(done),
                              "total": _fmt_bytes(total) if total else "-"})
        if st == "complete":
            produced = dest if dest.exists() else None
            if produced is None:  # followed by a renamed file
                for alt in dest.parent.glob(dest.stem + "*"):
                    if alt.is_file():
                        produced = alt
                        break
            if produced is None:
                raise RuntimeError("aria2 RPC finished but no file was found")
            return {"path": str(produced), "bytes": produced.stat().st_size}
        if st in ("error", "removed"):
            raise RuntimeError(str(status.get("errorMessage") or f"aria2 {st}")[:200])
        time.sleep(0.3)
    try:
        _rpc(rpc_url, "aria2.forceRemove", [*token, gid], timeout=5)
    except Exception:  # noqa: BLE001
        pass
    raise RuntimeError("aria2 RPC timed out")


# --------------------------------------------------------------------------- yt-dlp
def _engine_ytdlp(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    try:
        import yt_dlp
    except Exception as exc:  # noqa: BLE001
        raise EngineUnavailable(f"yt-dlp not installed: {exc}") from exc
    dest.parent.mkdir(parents=True, exist_ok=True)
    cancelled = {"flag": False}
    state = {"last": 0.0, "start": time.time(), "started": False}

    def hook(d: dict) -> None:
        status = d.get("status")
        if status == "downloading":
            got = d.get("downloaded_bytes") or 0
            state["started"] = True
            if max_bytes and got >= max_bytes:
                cancelled["flag"] = True
                raise yt_dlp.utils.DownloadCancelled("sample size reached")
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            now = time.time()
            if now - state["last"] >= 0.5:
                state["last"] = now
                pct = (got / total * 100.0) if total else 0.0
                sp = d.get("speed") or 0
                _put(progress_q, {"percent": f"{pct:.1f}%", "speed": f"{_fmt_bytes(sp)}/s" if sp else "",
                                  "status": "Downloading with yt-dlp…"})
        elif status == "finished":
            _put(progress_q, {"percent": "100%", "status": "Download finished — preparing file…"})

    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True,
        "outtmpl": str(dest.parent / (dest.stem + ".%(ext)s")),
        "format": "bestvideo*+bestaudio/best", "merge_output_format": "mp4",
        "retries": 2, "fragment_retries": 3, "socket_timeout": 30,
        "concurrent_fragment_downloads": 4, "nocheckcertificate": True,
        "http_headers": {"User-Agent": UA, **{k: v for k, v in (headers or {}).items() if v}},
        "progress_hooks": [hook],
    }
    # Cloudflare's anti-bot challenge answers yt-dlp's plain urllib stack with
    # "HTTP Error 403 caused by Cloudflare anti-bot challenge; try again with
    # --extractor-args \"generic:impersonate\"".  That impersonation needs
    # curl_cffi (a hard dependency) — without it yt-dlp refuses to run, so
    # the switch is only armed when the import actually works.
    if curl_cffi_available():
        opts["extractor_args"] = {"generic": {"impersonate": ["chrome"]}}
    if sample_secs and sample_secs > 0:
        opts["download_ranges"] = lambda info, ydl: [{"start_time": 0, "end_time": sample_secs}]
        opts["force_keyframes_at_cuts"] = False
    err = ""
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
    except Exception as exc:  # noqa: BLE001
        err = str(exc)
        if not cancelled["flag"]:
            raise RuntimeError(f"yt-dlp: {err[:240]}") from exc
    candidates = [p for p in dest.parent.glob(dest.stem + ".*")
                  if p.is_file() and not p.name.endswith((".part", ".ytdl"))]
    if dest.exists():
        produced = dest
    elif candidates:
        candidates.sort(key=lambda p: p.stat().st_size, reverse=True)
        produced = candidates[0]
    elif state["started"] and cancelled["flag"]:
        produced = dest.with_name(dest.name + ".part")
        if not produced.exists():
            raise RuntimeError(f"yt-dlp: {err[:240]}")
    else:
        raise RuntimeError(f"yt-dlp produced no file: {err[:200]}")
    return {"path": str(produced), "bytes": produced.stat().st_size if produced.exists() else 0,
            "partial": bool(cancelled["flag"])}


# --------------------------------------------------------------------------- ffmpeg HLS
def _engine_ffmpeg_hls(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    binary = shutil.which(config.FFMPEG) or shutil.which("ffmpeg")
    if not binary:
        raise EngineUnavailable("ffmpeg not found")
    dest.parent.mkdir(parents=True, exist_ok=True)
    all_headers = {k: v for k, v in (headers or {}).items() if v}
    agent = all_headers.pop("User-Agent", UA)
    hdr = "".join(f"{k}: {v}\r\n" for k, v in all_headers.items())
    cmd = [binary, "-y", "-hide_banner", "-loglevel", "info", "-user_agent", agent]
    if hdr:
        cmd += ["-headers", hdr]
    cmd += ["-i", url, "-c", "copy"]
    if sample_secs and sample_secs > 0:
        cmd += ["-t", str(int(sample_secs))]
    if dest.suffix.lower() == ".mp4":
        cmd += ["-movflags", "+faststart"]
    cmd.append(str(dest))
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          errors="ignore", timeout=max(120, int(getattr(config, "ENCODE_TIMEOUT", 3600) or 3600)))
    out = proc.stdout or ""
    dur = 0.0
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", out)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    for tm in re.finditer(r"time=(\d+):(\d+):(\d+(?:\.\d+)?)", out):
        if dur > 0:
            cur = int(tm.group(1)) * 3600 + int(tm.group(2)) * 60 + float(tm.group(3))
            _put(progress_q, {"percent": f"{min(100.0, cur / dur * 100.0):.1f}%"})
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
        tail = " | ".join([ln for ln in out.strip().splitlines() if ln.strip()][-3:])
        raise RuntimeError(f"ffmpeg exit {proc.returncode}: {tail[:240]}")
    return {"path": str(dest), "bytes": dest.stat().st_size}


# --------------------------------------------------------------------------- you-get
def _engine_you_get(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    binary = shutil.which("you-get") or str(Path(sys.executable).parent / "you-get")
    if not Path(binary).exists():
        raise EngineUnavailable("you-get not installed")
    if sample_secs or max_bytes:
        raise EngineUnavailable("you-get cannot stop early")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # you-get's option set has NO --header: its parser answers
    # "error: unrecognized arguments" and exits before a connection is made,
    # so custom headers cannot be forwarded through this engine.
    # -O takes the name WITHOUT the extension — you-get appends ".mp4"/".ts"
    # itself, so the file lands as <stem>.<ext>.
    cmd = [binary, "-o", str(dest.parent), "-O", dest.stem, url]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="ignore")
    produced = dest if dest.exists() and dest.stat().st_size > 0 else None
    if produced is None:
        candidates = [c for c in dest.parent.glob(dest.stem + ".*")
                      if c.is_file() and c.stat().st_size > 0]
        if candidates:
            produced = max(candidates, key=lambda c: c.stat().st_mtime)
    if proc.returncode != 0 or produced is None:
        tail = " | ".join([ln for ln in (proc.stdout or "").splitlines() if ln.strip()][-3:])
        raise RuntimeError(f"you-get exit {proc.returncode}: {tail[:240]}")
    if produced != dest:
        try:
            os.replace(produced, dest)
        except OSError:
            dest = produced
    return {"path": str(dest), "bytes": Path(dest).stat().st_size}


# --------------------------------------------------------------------------- Wget2
def _engine_wget2(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    binary = shutil.which("wget2")
    if not binary:
        raise EngineUnavailable("wget2 not installed")
    if sample_secs or max_bytes:
        raise EngineUnavailable("wget2 early stop not supported")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # GNU Wget2 has NO "--show-progress" flag — that spelling belonged to the
    # old wget2 alpha.  The released wget2 rejects it with
    # "exit 2: Unknown option 'show-progress'", so the engine died before it
    # ever opened the connection.  Wget2's own switch is
    # "--progress=TYPE[:STYLE]"; we never parse its output, so it stays off.
    cmd = [binary, "-q", "-O", str(dest), "--continue", url]
    # send the browser UA too — wget2's default "Wget2/x.y" UA is refused by
    # most CDNs (and outright blocked by Cloudflare-fronted ones).
    all_headers = {"User-Agent": UA, **{k: v for k, v in (headers or {}).items() if v}}
    for k, v in all_headers.items():
        cmd += ["--header", f"{k}: {v}"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="ignore")
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
        tail = " | ".join([ln for ln in (proc.stdout or "").splitlines() if ln.strip()][-3:])
        raise RuntimeError(f"wget2 exit {proc.returncode}: {tail[:240]}")
    return {"path": str(dest), "bytes": dest.stat().st_size}


# --------------------------------------------------------------------------- Axel
def _engine_axel(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    binary = shutil.which("axel")
    if not binary:
        raise EngineUnavailable("axel not installed")
    if sample_secs or max_bytes:
        raise EngineUnavailable("axel early stop not supported")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # axel 2.x takes raw "Key: Value" strings via --header and the browser UA
    # via --user-agent.  Without them the CDN sees axel's own UA and answers
    # 403 (it did exactly that in production).
    cmd = [binary, "-q", "-o", str(dest), "-n", "8", "--user-agent", UA]
    for k, v in (headers or {}).items():
        if v and k.lower() != "user-agent":
            cmd += ["--header", f"{k}: {v}"]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="ignore")
    if proc.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
        tail = " | ".join([ln for ln in (proc.stdout or "").splitlines() if ln.strip()][-3:])
        raise RuntimeError(f"axel exit {proc.returncode}: {tail[:240]}")
    return {"path": str(dest), "bytes": dest.stat().st_size}


# --------------------------------------------------------------------------- N_m3u8DL-RE
def _engine_nm3u8dlre(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
    binary = shutil.which("N_m3u8DL-RE") or shutil.which("N_m3u8DL-RE.exe")
    if not binary:
        raise EngineUnavailable("N_m3u8DL-RE not installed")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # --tmp-dir keeps N_m3u8DL-RE's scratch (segments, meta json) inside the
    # job's work dir; by default it would drop them in the bot's cwd.
    tmp_dir = dest.parent / ".nm3u8"
    cmd = [binary, url, "--save-dir", str(dest.parent), "--save-name", dest.stem,
           "--tmp-dir", str(tmp_dir), "--auto-select", "--no-log", "--disable-update-check"]
    # N_m3u8DL-RE takes "Key: Value" headers via -H/--header (one per flag).
    # Without the Referer the CDN behind a Cloudflare-fronted host answers 403.
    all_headers = {"User-Agent": UA, **{k: v for k, v in (headers or {}).items() if v}}
    for k, v in all_headers.items():
        cmd += ["--header", f"{k}: {v}"]
    ff = shutil.which(config.FFMPEG) or shutil.which("ffmpeg")
    if ff:
        cmd += ["--ffmpeg-binary-path", ff]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="ignore")
    produced = dest if dest.exists() else None
    if produced is None:
        # N_m3u8DL-RE appends the container extension (.mp4/.mkv) itself
        candidates = [c for c in dest.parent.glob(dest.stem + ".*")
                      if c.is_file() and c.stat().st_size > 0]
        if candidates:
            produced = max(candidates, key=lambda c: c.stat().st_mtime)
    if proc.returncode != 0 or produced is None:
        tail = " | ".join([ln for ln in (proc.stdout or "").splitlines() if ln.strip()][-3:])
        raise RuntimeError(f"N_m3u8DL-RE exit {proc.returncode}: {tail[:240]}")
    if produced != dest:
        try:
            os.replace(produced, dest)
        except OSError:
            dest = produced
    return {"path": str(dest), "bytes": Path(dest).stat().st_size}

_ENGINES = {
    "ytdlp": _engine_ytdlp,
    "aria2_rpc": _engine_aria2_rpc,
    "aria2_cli": _engine_aria2_cli,
    "curl_cffi": _engine_curl_cffi,
    "http": _engine_http,
    "ffmpeg_hls": _engine_ffmpeg_hls,
    "you_get": _engine_you_get,
    "wget2": _engine_wget2,
    "axel": _engine_axel,
    "nm3u8dlre": _engine_nm3u8dlre,
}


# --------------------------------------------------------------------------- public API
def download(url: str, dest_dir: str | Path, filename: str, *, headers: dict | None = None,
             order: list[str] | None = None, progress_q=None, sample_secs: int = 0,
             max_bytes: int = 0, kind: str = "auto", label: str = "",
             job_id: str | None = None) -> dict:
    """Download ``url`` with engine fallback.

    ``job_id`` tags any subprocess an engine spawns so the job manager can
    cancel it in isolation (see ``terminate_job``).
    Returns {"ok": True, "path", "engine", "tried":[{engine, ok, error}], "partial"}.
    Raises EngineError when every engine fails.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / filename
    engines = [e for e in (order or order_for(url, kind=kind, max_bytes=max_bytes)) if e in _ENGINES]
    tried: list[dict] = []
    for name in engines:
        fn = _ENGINES[name]
        attempts = 2 if name in ("curl_cffi", "http") else 1
        res = None
        last_exc: Exception | None = None
        for _attempt in range(attempts):
            try:
                res = fn(url, dest, headers or {}, progress_q, sample_secs, max_bytes, job_id=job_id)
                last_exc = None
                break
            except EngineUnavailable as exc:
                log.debug("engine %s skipped: %s", name, exc)
                tried.append({"engine": name, "ok": False, "skipped": str(exc)})
                last_exc = None
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                if _attempt + 1 < attempts:
                    time.sleep(0.4)
        if last_exc is not None:
            err = str(last_exc)[:300]
            record(name, False, err)
            tried.append({"engine": name, "ok": False, "error": err})
            log.warning("engine %s failed for %s: %s", name, label or url[:80], err)
            continue
        if res is None:
            continue  # unavailable (already recorded in tried)
        path = res.get("path") or str(dest)
        if not Path(path).exists():
            err = "engine reported success but the file is missing"
            record(name, False, err)
            tried.append({"engine": name, "ok": False, "error": err})
            continue
        record(name, True)
        tried.append({"engine": name, "ok": True})
        partial = bool(res.get("partial"))
        log.info("engine %s won for %s (%s bytes%s)", name, label or url[:80],
                 res.get("bytes"), ", partial" if partial else "")
        _put(progress_q, {"engine": name, "status": f"⬇️ Engine: {ENGINE_LABELS.get(name, name)}"})
        _put(progress_q, {"percent": "100%", "finished": not partial, "filename": path})
        return {"ok": True, "path": path, "engine": name, "tried": tried, "partial": partial,
                "bytes": res.get("bytes", 0)}
    summary = "; ".join(f"{t['engine']}: {t.get('error') or t.get('skipped')}" for t in tried) or "no engine available"
    raise EngineError(f"All download engines failed — {summary[:400]}")


def last_engine_from_queue(progress_q) -> str:
    """Read pending queue events and return the last engine name found (for tests)."""
    found = ""
    try:
        while not progress_q.empty():
            ev = progress_q.get_nowait()
            if isinstance(ev, dict) and ev.get("engine"):
                found = str(ev["engine"])
    except Exception:  # noqa: BLE001
        pass
    return found
