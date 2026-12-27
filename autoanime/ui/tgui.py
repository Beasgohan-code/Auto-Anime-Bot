"""Display-width-aware monospace table rendering for Telegram.

Extracted from Beasgohan-code/Manhua-Bot (GPL-3.0) — see LICENSES/NOTICE.
Telegram has no table markup, so real alignment only survives inside
``<pre>`` where the font is fixed-width; emoji and CJK occupy two cells,
which every helper here accounts for.
"""
from __future__ import annotations

from html import escape as _h
from typing import Any, Optional, Sequence


def pre(text: str, language: str = "") -> str:
    if language:
        return f'<pre><code class="language-{language}">{_h(text)}</code></pre>'
    return f"<pre>{_h(text)}</pre>"


def _dwidth(s: str) -> int:
    """Display width: emoji and CJK occupy two cells in monospace fonts."""
    import unicodedata

    w = 0
    for ch in s:
        if unicodedata.combining(ch):
            continue
        if unicodedata.east_asian_width(ch) in ("W", "F") or ord(ch) >= 0x1F300:
            w += 2
        else:
            w += 1
    return w


def _pad(s: str, width: int, how: str = "l") -> str:
    gap = max(0, width - _dwidth(s))
    if how == "r":
        return " " * gap + s
    if how == "c":
        left = gap // 2
        return " " * left + s + " " * (gap - left)
    return s + " " * gap


def table(
    headers: Sequence[Any],
    rows: Sequence[Sequence[Any]],
    align: Optional[Sequence[str]] = None,
    max_col: int = 18,
    borders: bool = True,
) -> str:
    """Monospaced table with box-drawing borders (Manhua-Bot tgui.table)."""
    cols = len(headers)
    align = list(align or ["l"] * cols)
    align += ["l"] * (cols - len(align))

    def cell(v: Any) -> str:
        s = str(v)
        if _dwidth(s) <= max_col:
            return s
        out = ""
        for ch in s:
            if _dwidth(out + ch) > max_col - 1:
                break
            out += ch
        return out + "…"

    body = [[cell(r[i]) if i < len(r) else "" for i in range(cols)] for r in rows]
    widths = [_dwidth(cell(hd)) for hd in headers]
    for r in body:
        for i, v in enumerate(r):
            widths[i] = max(widths[i], _dwidth(v))

    def fmt(vals: Sequence[str]) -> str:
        return "│ " + " │ ".join(
            _pad(v, widths[i], align[i]) for i, v in enumerate(vals)
        ) + " │"

    if not borders:
        # Lightweight variant for narrow screens / long lists.
        def fmt_plain(vals: Sequence[str]) -> str:
            return " │ ".join(_pad(v, widths[i], align[i]) for i, v in enumerate(vals))

        lines = [
            fmt_plain([cell(x) for x in headers]),
            "─┼─".join("─" * w for w in widths),
        ]
        lines += [fmt_plain(r) for r in body]
        return pre("\n".join(lines))

    top = "┌─" + "─┬─".join("─" * w for w in widths) + "─┐"
    mid = "├─" + "─┼─".join("─" * w for w in widths) + "─┤"
    bot = "└─" + "─┴─".join("─" * w for w in widths) + "─┘"
    lines = [top, fmt([cell(x) for x in headers]), mid]
    lines += [fmt(r) for r in body]
    lines.append(bot)
    return pre("\n".join(lines))


def columns(items: Sequence[Any], cols: int = 2, gap: int = 2) -> str:
    """Lay a flat list out in aligned monospaced columns (column-major)."""
    vals = [str(i) for i in items]
    if not vals:
        return ""
    cols = max(1, cols)
    import math

    rows_n = math.ceil(len(vals) / cols)
    grid = [vals[c * rows_n: (c + 1) * rows_n] for c in range(cols)]
    widths = [max((_dwidth(v) for v in col), default=0) for col in grid]
    lines = []
    for r in range(rows_n):
        parts = [
            _pad(grid[c][r], widths[c])
            for c in range(cols)
            if r < len(grid[c])
        ]
        lines.append((" " * gap).join(parts).rstrip())
    return pre("\n".join(lines))


def kv_table(pairs: Sequence[tuple], max_col: int = 22) -> str:
    return table(["Field", "Value"], [[k, v] for k, v in pairs], max_col=max_col)


def bar(pct: float, width: int = 12, fill: str = "█", empty: str = "░") -> str:
    pct = max(0.0, min(100.0, float(pct or 0)))
    n = int(round(width * pct / 100.0))
    return fill * n + empty * (width - n)


def trunc(txt: str, max_len: int = 40) -> str:
    if len(txt) <= max_len:
        return txt
    cut = txt[:max_len]
    pos = max(cut.rfind(" "), cut.rfind("-"), cut.rfind("_"))
    return cut[:pos] if pos != -1 else cut


def extract_title(title: str) -> str:
    """The display title: strips "(scanlator)" suffixes and alt-name splits."""
    if not title:
        return "Unknown"
    title = title.strip()
    m = _re.match(r"^([^(]+)", title)
    if m:
        main = m.group(1).strip()
        if main and len(main) > 3:
            title = main
    for sep in [" / ", "/ ", " /", " | ", "| ", " |", " || "]:
        if sep in title:
            parts = title.split(sep)
            if parts and len(parts[0].strip()) > 3:
                title = parts[0].strip()
                break
    title = _re.sub(r"\s*\([^)]*\)\s*$", "", title)
    return _re.sub(r"\s+", " ", title).strip() or "Unknown"


import re as _re  # noqa: E402  (kept at the end like the reference module's helpers)
