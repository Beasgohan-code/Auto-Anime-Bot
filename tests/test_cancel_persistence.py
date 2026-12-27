"""Durable cancellation state (restart regression).

A cancelled job must stay cancelled across restarts: the cancel has to be
written to the persistent queue BEFORE the worker/task is stopped, and
restart recovery must never resurrect 'cancelled' rows.
"""
import asyncio
import json

import pytest


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def init_db():
    import autoanime.db as db_mod
    _run(db_mod.db.init())


@pytest.fixture
def fresh_manager(init_db):
    from autoanime.services.jobs import manager

    async def _drain():
        while not manager.queue.empty():
            manager.queue.get_nowait()
            manager.queue.task_done()

    _run(_drain())
    manager.active.clear()
    manager._run_tasks.clear()
    yield manager
    _run(_drain())
    manager.active.clear()
    manager._run_tasks.clear()


def _clear_db():
    import autoanime.db as db_mod

    async def wipe():
        rows = await db_mod.db.list_queued_jobs("queued")
        for r in rows:
            await db_mod.db.drop_queued_job(r["id"])
        for r in await db_mod.db.list_queued_jobs("cancelled"):
            await db_mod.db.drop_queued_job(r["id"])

    _run(wipe())


class FakeTask:
    def __init__(self):
        self.was_cancelled = False

    def done(self):
        return False

    def cancel(self):
        self.was_cancelled = True
        return True


def test_cancel_queued_job_writes_cancelled_status_to_db(fresh_manager):
    from autoanime.services.jobs import Job
    import autoanime.db as db_mod

    _clear_db()
    mgr = fresh_manager
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-cq")
    mgr.queue.put_nowait(job)
    _run(mgr._persist_job(job))

    assert _run(mgr.cancel_job("job-cq")) is True
    rows = _run(db_mod.db.list_queued_jobs("cancelled"))
    assert any(r["id"] == "job-cq" for r in rows), \
        "queued-job cancel must be durable BEFORE any restart can happen"
    assert _run(db_mod.db.list_queued_jobs("queued")) == [], \
        "a cancelled job must not remain queued in the db"


def test_cancel_active_job_writes_cancelled_status_to_db(fresh_manager):
    from autoanime.services.jobs import Job
    import autoanime.db as db_mod

    _clear_db()
    mgr = fresh_manager
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-ca")
    mgr.active["job-ca"] = job
    task = FakeTask()
    mgr._run_tasks["job-ca"] = task
    _run(mgr._persist_job(job))
    _run(db_mod.db.mark_job_status("job-ca", "running"))

    assert _run(mgr.cancel_job("job-ca")) is True
    assert task.was_cancelled
    rows = _run(db_mod.db.list_queued_jobs("cancelled"))
    assert any(r["id"] == "job-ca" for r in rows), \
        "running-job cancel must be durable before reset_stale_jobs can see it"


def test_reset_stale_jobs_never_touches_cancelled_rows(init_db):
    """db-level guarantee: only 'running' rows are reset to 'queued'."""
    import autoanime.db as db_mod

    _clear_db()

    async def seed():
        await db_mod.db.save_queued_job("job-done-c", json.dumps({"kind": "episode"}))
        await db_mod.db.mark_job_status("job-done-c", "cancelled")
        await db_mod.db.save_queued_job("job-was-running", json.dumps({"kind": "episode"}))
        await db_mod.db.mark_job_status("job-was-running", "running")

    _run(seed())
    reset = _run(db_mod.db.reset_stale_jobs())
    assert reset == 1
    assert len(_run(db_mod.db.list_queued_jobs("cancelled"))) == 1, \
        "cancelled rows must survive reset_stale_jobs"
    ids = [r["id"] for r in _run(db_mod.db.list_queued_jobs("queued"))]
    assert ids == ["job-was-running"]


def test_recover_purges_cancelled_rows_and_never_requeues_them(init_db, monkeypatch):
    from autoanime.services.jobs import JobManager
    import autoanime.db as db_mod

    _clear_db()

    async def seed():
        await db_mod.db.save_queued_job("job-dead", json.dumps({
            "kind": "episode", "user_id": 1, "chat_id": 1, "title": "T",
            "season": "1", "episode": "1", "url": "", "source": "",
            "qualities": [], "synopsis": "", "genres": [], "score": None,
            "year": None, "audio": "", "announce": False, "extra": {}, "encode": None,
        }))
        await db_mod.db.mark_job_status("job-dead", "cancelled")

    _run(seed())
    mgr = JobManager()
    mgr._persist = True
    dropped = []
    real_drop = db_mod.db.drop_queued_job

    async def spy_drop(job_id):
        dropped.append(job_id)
        await real_drop(job_id)

    monkeypatch.setattr(db_mod.db, "drop_queued_job", spy_drop)
    recovered = _run(mgr.recover())
    assert recovered == 0
    assert "job-dead" in dropped, "cancelled rows must be purged at startup"
    assert _run(db_mod.db.list_queued_jobs("cancelled")) == []


def test_shutdown_cancel_still_requeues_the_job(fresh_manager):
    """Non-user cancellation (worker shutdown) must remain recoverable."""
    from autoanime.services.jobs import Job
    import autoanime.db as db_mod

    _clear_db()
    mgr = fresh_manager
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-shut")
    _run(mgr._persist_job(job))
    # no cancel_reason → shutdown path
    _run(mgr._on_cancelled(job))
    rows = _run(db_mod.db.list_queued_jobs("queued"))
    assert any(r["id"] == "job-shut" for r in rows), \
        "shutdown cancel must keep the job recoverable"


def test_user_cancelled_job_is_gone_from_the_durable_queue(fresh_manager):
    from autoanime.services.jobs import Job
    import autoanime.db as db_mod

    _clear_db()
    mgr = fresh_manager
    job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-user")
    job.extra["cancel_reason"] = "user"
    _run(mgr._persist_job(job))
    _run(mgr._on_cancelled(job))
    assert _run(db_mod.db.list_queued_jobs("queued")) == []
    assert _run(db_mod.db.list_queued_jobs("cancelled")) == [], \
        "user-cancel flow ends with the row dropped"
