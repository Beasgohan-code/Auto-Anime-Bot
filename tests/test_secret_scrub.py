"""Secret scrubbing in owner error reports (security phase).

Error cards reach the owner's DM with exception text + tracebacks.
Anything that looks like a credential — Telegram bot tokens,
``KEY=value`` secrets, long base64 session strings — must be redacted
before it ever leaves the process.
"""
import pytest

from autoanime.services import errorlog


def _run(coro):
    import asyncio
    return asyncio.run(coro)


def test_bot_tokens_are_redacted():
    text, _ = errorlog._format_detail(
        RuntimeError("auth failed for 7123456789:AAHdqTcvCH1vGWJxfSebSFTs5VQB2pvGSFB tal"))
    assert "7123456789:AAHdqTcv" not in text
    assert "[redacted-token]" in text


def test_key_value_secrets_are_redacted():
    text, _ = errorlog._format_detail(
        RuntimeError("config bad: BOT_TOKEN=abc:def123 API_HASH=deadbeefcafe1234 DATABASE_URL=postgres://u:p@h/db"))
    assert "abc:def123" not in text
    assert "deadbeefcafe1234" not in text
    assert "postgres://u:p@h/db" not in text
    assert "[redacted]" in text


def test_long_session_strings_are_redacted():
    session = "A" * 60 + "=="  # telegram session-shaped run
    text, _ = errorlog._format_detail(RuntimeError(f"bad session {session} here"))
    assert session not in text
    assert "[redacted]" in text


def test_tracebacks_are_scrubbed():
    try:
        raise RuntimeError("connect with BOT_TOKEN=supersecretvalue123")
    except RuntimeError as exc:
        _text, trace = errorlog._format_detail(exc)
    assert "supersecretvalue123" not in trace


def test_normal_text_is_untouched():
    text, _ = errorlog._format_detail(RuntimeError("job 4f2a failed for E7"))
    assert "job 4f2a failed for E7" in text
    text2, _ = errorlog._format_detail(RuntimeError("https://example.com/watch?v=abc"))
    assert "https://example.com/watch?v=abc" in text2


def test_error_card_carries_no_secrets():
    try:
        raise RuntimeError("upload failed 7123456789:AAHdqTcvCH1vGWJxfSebSFTs5VQB2pvGSFB")
    except RuntimeError as exc:
        detail, trace = errorlog._format_detail(exc)
        html = errorlog._card("Job failed", detail, context={"Job": "x"},
                              trace=trace)
    assert "AAHdqTcvCH1vGWJxfSebSFTs5VQB2pvGSFB" not in html
    assert "[redacted-token]" in html


def test_report_error_sends_scrubbed_card(monkeypatch):
    from autoanime.services import errorlog as el
    sent = []

    async def fake_send(client, chat_id, html, **kw):
        sent.append(html)

    import autoanime.ui.send as send_module
    monkeypatch.setattr(send_module, "send_card", fake_send)
    monkeypatch.setattr(el, "_recent", {})
    monkeypatch.setattr(el, "_window", [])
    monkeypatch.setattr(el.config, "OWNER_ID", 999)
    monkeypatch.setattr(el.config, "OWNER_ERROR_REPORTS", True)

    class FakeManager:
        client = object()

    import autoanime.services.jobs as jobs_module
    monkeypatch.setattr(jobs_module, "manager", FakeManager())

    _run(el.report_error("Oops", RuntimeError("token 7123456789:AAHdqTcvCH1vGWJxfSebSFTs5VQB2pvGSFB leaked")))
    assert sent and "AAHdqTcv" not in sent[0]
