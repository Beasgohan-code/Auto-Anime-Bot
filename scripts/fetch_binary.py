#!/usr/bin/env python3
"""Download N_m3u8DL-RE into ./binary (optional stream downloader).

The bot works without it (anime_sources.streamdl falls back to ffmpeg), but
N_m3u8DL-RE is faster for HLS/DASH streams.

Usage:  python scripts/fetch_binary.py [target_dir]
"""
from __future__ import annotations

import io
import os
import platform
import stat
import sys
import tarfile
import zipfile
from pathlib import Path

import requests

# Release repos, newest first.  The old Howard20181 fork answers 404 on the
# GitHub API, which used to make this script fail on every run; the upstream
# nilaoda/N_m3u8DL-RE is the source of truth and the fork stays as a backup.
REPOS = ("nilaoda/N_m3u8DL-RE", "Howard20181/N_m3u8DL-RE")
GITHUB_API = "https://api.github.com/repos/{repo}/releases/latest"


def _target() -> tuple[str, str]:
    """(asset name fragment for this platform, binary name inside the archive)."""
    system = platform.system().lower()
    arch = platform.machine().lower()
    arm = arch in ("arm64", "aarch64")
    if system == "windows":
        return "win-x64", "N_m3u8DL-RE.exe"
    if system == "darwin":
        return ("osx-arm64" if arm else "osx-x64"), "N_m3u8DL-RE"
    return ("linux-arm64" if arm else "linux-x64"), "N_m3u8DL-RE"


def _latest_asset(repo: str, want: str) -> dict | None:
    """The newest release asset for this platform (zip or tar.gz)."""
    try:
        r = requests.get(GITHUB_API.format(repo=repo), timeout=30,
                         headers={"Accept": "application/vnd.github+json"})
    except Exception as exc:  # noqa: BLE001
        print(f"{repo}: release lookup failed ({exc})")
        return None
    if r.status_code != 200:
        print(f"{repo}: release lookup returned HTTP {r.status_code}")
        return None
    assets = r.json().get("assets") or []
    # current layout: N_m3u8DL-RE_<version>_<platform>_<date>.tar.gz / .zip
    # older layout:   N_m3u8DL-RE_<platform>.zip
    for asset in assets:
        name = str(asset.get("name") or "")
        if want in name and name.endswith((".zip", ".tar.gz")):
            return asset
    print(f"{repo}: no release asset for {want}")
    return None


def _extract(blob: bytes, asset_name: str, binary_name: str) -> bytes | None:
    """Pull the executable out of the release archive."""
    if asset_name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            for name in zf.namelist():
                if os.path.basename(name) == binary_name:
                    return zf.read(name)
        return None
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
        for member in tf.getmembers():
            if member.isfile() and os.path.basename(member.name) == binary_name:
                fh = tf.extractfile(member)
                if fh:
                    return fh.read()
    return None


def main() -> int:
    want, binary_name = _target()
    target_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else \
        Path(__file__).resolve().parent.parent / "binary"
    for repo in REPOS:
        asset = _latest_asset(repo, want)
        if not asset:
            continue
        print(f"Downloading {asset['name']} from {repo} ...")
        try:
            blob = requests.get(asset["browser_download_url"], timeout=300).content
        except Exception as exc:  # noqa: BLE001
            print(f"{repo}: download failed ({exc})")
            continue
        data = _extract(blob, asset["name"], binary_name)
        if not data:
            print(f"{repo}: {binary_name} not found inside {asset['name']}")
            continue
        target_dir.mkdir(parents=True, exist_ok=True)
        out = target_dir / binary_name
        out.write_bytes(data)
        if os.name != "nt":
            out.chmod(out.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        print(f"Saved {out}")
        return 0
    print("Could not fetch N_m3u8DL-RE from any known repo")
    return 1


if __name__ == "__main__":
    sys.exit(main())
