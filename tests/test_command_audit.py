"""Command + callback audit (Phase 6).

Every registered command must have a real handler, every button head must
reach the router, admin/owner callbacks must enforce permissions
server-side, and ``/cancel`` must be connected to the actual job manager
with ownership checks.
"""
import asyncio

import pytest

from autoanime.testing import MockCallbackQuery, MockChat, MockMessage, MockUser


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def init_db():
    import autoanime.db as db_mod
    _run(db_mod.db.init())


# ---------------------------------------------------------------- command map
def test_every_registered_command_maps_to_a_callable_handler():
    from autoanime.handlers import _command_map
    cmap = _command_map()
    assert len(cmap) >= 40
    for name, fn in cmap.items():
        assert callable(fn), f"command /{name} has no callable handler"
        assert getattr(fn, "__module__", "").startswith("autoanime.handlers"), \
            f"/{name} points outside the handlers package"


def test_command_map_has_no_stale_names():
    import inspect
    from autoanime.handlers import _command_map
    for name, fn in _command_map().items():
        sig = inspect.signature(fn)
        assert len(sig.parameters) >= 2, f"/{name} handler takes no (client, message)"


# ---------------------------------------------------------------- button routes
def test_router_handles_every_button_head():
    import re
    import pathlib
    from autoanime.handlers import callbacks as cb_mod

    router_src = pathlib.Path("autoanime/handlers/callbacks.py").read_text()
    handled = set(re.findall(r'data == "([a-z_]+)"', router_src))
    handled |= set(re.findall(r'data\.startswith\("([a-z_]+):', router_src))
    handled |= set(re.findall(r'head == "([a-z_]+)"', router_src))

    missing = []
    for f in list(pathlib.Path("autoanime/ui").glob("*.py")) + \
            list(pathlib.Path("autoanime/handlers").glob("*.py")):
        for m in re.finditer(r"""btn\(\s*[^,]+,\s*["']([a-zA-Z_]+)(?::[^"']*)?["']""", f.read_text()):
            head = m.group(1)
            if head not in handled:
                missing.append(f"{f.name}: {head}")
    assert not missing, f"button heads with no router branch: {sorted(set(missing))}"


# ---------------------------------------------------------------- permissions
def test_admin_and_owner_callbacks_enforce_permissions(mock_client, init_db):
    from autoanime.handlers import admin, owner

    stranger = MockUser(424242, "Stranger", "stranger")
    cb = MockCallbackQuery(data="adm:logs", from_user=stranger,
                           message=MockMessage(1, MockChat(stranger.id), text="manage"))
    _run(admin.cb_admin(mock_client, cb, "logs", ""))
    assert any("Admins only" in (a[0] or "") for a in cb.answers)

    cb2 = MockCallbackQuery(data="own:encmode", from_user=stranger,
                            message=MockMessage(2, MockChat(stranger.id), text="panel"))
    _run(owner.cb_owner(mock_client, cb2, "encmode", ""))
    assert any("Owner only" in (a[0] or "") for a in cb2.answers)


# ---------------------------------------------------------------- job cancel
@pytest.fixture
def fresh_manager():
    from autoanime.services.jobs import manager

    async def _drain():
        while not manager.queue.empty():
            manager.queue.get_nowait()
            manager.queue.task_done()

    _run(_drain())
    old_active, old_tasks = dict(manager.active), dict(manager._run_tasks)
    old_stats = dict(manager.stats)
    manager.active.clear()
    manager._run_tasks.clear()
    yield manager
    _run(_drain())
    manager.active.clear()
    manager.active.update(old_active)
    manager._run_tasks.clear()
    manager._run_tasks.update(old_tasks)
    manager.stats.clear()
    manager.stats.update(old_stats)


def test_jobs_for_user_scopes_active_and_queued(fresh_manager):
    from autoanime.services.jobs import Job
    mgr = fresh_manager

    class FakeTask:
        def done(self):
            return False

    mine = Job(kind="episode", user_id=42, chat_id=42, title="Mine", id="job-mine")
    other = Job(kind="episode", user_id=7, chat_id=7, title="Other", id="job-other")
    queued = Job(kind="episode", user_id=42, chat_id=42, title="Queued", id="job-queued")
    mgr.active["job-mine"] = mine
    mgr.active["job-other"] = other
    mgr.queue.put_nowait(queued)
    mgr._run_tasks["job-mine"] = FakeTask()

    ids = [j.id for j in mgr.jobs_for_user(42)]
    assert "job-mine" in ids and "job-queued" in ids
    assert "job-other" not in ids, "a user must never see another user's jobs"


def test_get_job_finds_active_and_queued(fresh_manager):
    from autoanime.services.jobs import Job
    mgr = fresh_manager
    active = Job(kind="episode", user_id=1, chat_id=1, title="A", id="job-a")
    queued = Job(kind="episode", user_id=1, chat_id=1, title="Q", id="job-q")
    mgr.active["job-a"] = active
    mgr.queue.put_nowait(queued)
    assert mgr.get_job("job-a") is active
    assert mgr.get_job("job-q") is queued
    assert mgr.get_job("nope") is None


def test_cancel_cmd_cancels_running_job(mock_client, fresh_manager, init_db, monkeypatch):
    from autoanime.handlers import admin
    from autoanime.services.jobs import Job

    async def fake_noop(*a, **kw):
        return None

    mgr = fresh_manager
    job = Job(kind="episode", user_id=42, chat_id=42, title="Big show",
              episode="2", id="job-x1")
    mgr.active["job-x1"] = job
    cancelled = []

    async def fake_cancel(jid):
        cancelled.append(jid)
        return True

    monkeypatch.setattr(mgr, "cancel_job", fake_cancel)
    user = MockUser(42, "U", "u")
    msg = MockMessage(10, MockChat(42), text="/cancel", from_user=user)
    _run(admin.cancel_cmd(mock_client, msg))
    assert "job-x1" in cancelled
    cards_sent = [c.text for c in mock_client.find(42)]
    assert any("1</b> job" in t for t in cards_sent), cards_sent


def test_cancel_cmd_without_jobs_keeps_original_meaning(mock_client, fresh_manager, init_db):
    from autoanime.handlers import admin
    user = MockUser(43, "U", "u")
    msg = MockMessage(11, MockChat(43), text="/cancel", from_user=user)
    _run(admin.cancel_cmd(mock_client, msg))
    texts = [c.text for c in mock_client.find(43)]
    assert any("Pending input cleared" in t for t in texts)


def test_cancel_cmd_admin_can_cancel_any_job_by_id(mock_client, fresh_manager, init_db, monkeypatch):
    from autoanime.handlers import admin
    import config as cfg
    from autoanime.services.jobs import Job

    mgr = fresh_manager
    job = Job(kind="episode", user_id=7, chat_id=7, title="X", id="job-admin-target")
    mgr.active["job-admin-target"] = job
    cancelled = []

    async def fake_cancel(jid):
        cancelled.append(jid)
        return True

    monkeypatch.setattr(mgr, "cancel_job", fake_cancel)
    monkeypatch.setattr(admin, "is_admin", lambda uid: _is_admin(monkeypatch, uid))
    owner_id = cfg.OWNER_ID
    admin_user = MockUser(owner_id, "Owner", "owner")
    msg = MockMessage(12, MockChat(owner_id), text="/cancel job-admin-target",
                      from_user=admin_user)
    _run(admin.cancel_cmd(mock_client, msg))
    assert "job-admin-target" in cancelled


def _is_admin(monkeypatch, uid):
    import config as cfg
    return uid == cfg.OWNER_ID


def test_jcancel_callback_ownership(mock_client, fresh_manager, init_db):
    from autoanime.handlers import callbacks as cb_mod
    from autoanime.services.jobs import Job

    mgr = fresh_manager
    job = Job(kind="episode", user_id=42, chat_id=42, title="T", id="job-own1")
    mgr.active["job-own1"] = job

    owner = MockUser(42, "U", "u")
    cb = MockCallbackQuery(data="jcancel:job-own1", from_user=owner,
                           message=MockMessage(20, MockChat(42), text="progress"))
    _run(cb_mod.callback_router(mock_client, cb))
    assert job.cancelled is True
    assert any("cancel" in (a[0] or "").lower() for a in cb.answers)


def test_jcancel_callback_rejects_stranger(mock_client, fresh_manager, init_db):
    from autoanime.handlers import callbacks as cb_mod
    from autoanime.services.jobs import Job

    mgr = fresh_manager
    job = Job(kind="episode", user_id=42, chat_id=42, title="T", id="job-own2")
    mgr.active["job-own2"] = job
    stranger = MockUser(777, "S", "s")
    cb = MockCallbackQuery(data="jcancel:job-own2", from_user=stranger,
                           message=MockMessage(21, MockChat(777), text="progress"))
    _run(cb_mod.callback_router(mock_client, cb))
    assert job.cancelled is False
    assert any("not your job" in (a[0] or "").lower() for a in cb.answers)


def test_jcancel_unknown_job_answers_gracefully(mock_client, fresh_manager, init_db):
    from autoanime.handlers import callbacks as cb_mod
    user = MockUser(42, "U", "u")
    cb = MockCallbackQuery(data="jcancel:missing", from_user=user,
                           message=MockMessage(22, MockChat(42), text="progress"))
    _run(cb_mod.callback_router(mock_client, cb))
    assert any("no running" in (a[0] or "").lower() or "finished" in (a[0] or "").lower()
               for a in cb.answers)


# ---------------------------------------------------------------- help text
def test_help_documents_job_cancellation():
    from autoanime.handlers.start import HELP_COMMANDS
    entry = next((d for c, d in HELP_COMMANDS if c == "cancel"), None)
    assert entry is not None and "job" in entry.lower()


def test_progress_card_carries_a_cancel_button():
    from autoanime.services.jobs import Job, JobManager
    from autoanime.ui.keys import btn
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-kb")
    markup = JobManager._progress_kb(job)
    datas = [b.callback_data for row in markup.inline_keyboard for b in row]
    assert "jcancel:job-kb" in datas
