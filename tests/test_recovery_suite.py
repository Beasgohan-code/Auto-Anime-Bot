"""Restart-recovery + worker-concurrency regression suite (audit A7).

Drives the REAL JobManager against a REAL Database file:

- jobs that were queued / in flight at "crash" time are re-queued by
  ``recover()`` exactly once, with no duplicate rows;
- cancelled jobs stay cancelled across restarts (durable rows purged);
- unreadable payloads are dropped, not crashed on;
- a failing job never blocks or corrupts concurrent successful ones;
- a failed job is durably marked ``failed`` and never re-queued by a
  later restart.
"""
import asyncio
import json

import pytest

from autoanime.services.jobs import Job, JobManager

from autoanime import db as db_mod


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def database(tmp_path, monkeypatch):
    db = db_mod.Database(tmp_path / "recovery.db")
    _run(db.init())
    monkeypatch.setattr(db_mod, "db", db)
    return db


@pytest.fixture
def quiet_errors(monkeypatch):
    from autoanime.services import errorlog as el
    el._recent.clear()
    el._window.clear()

    async def no_report(*a, **kw):
        return None

    monkeypatch.setattr(el, "report_error", no_report)


def _job(job_id, title):
    return Job(kind="episode", user_id=1, chat_id=1, title=title, id=job_id)


async def _status(db, job_id):
    def work(conn):
        row = conn.execute("SELECT status FROM job_queue WHERE id = ?", (job_id,)).fetchone()
        return row[0] if row else None
    return await db._run(work)


# ------------------------------------------------------------------ recovery
def test_restart_recovery_requeues_queued_jobs_once(database, quiet_errors):
    async def scenario():
        crashed = JobManager()
        crashed._persist = True
        for jid in ("r1", "r2", "r3"):
            await crashed.enqueue(_job(jid, f"T-{jid}"))

        fresh = JobManager()
        fresh._persist = True
        recovered = await fresh.recover()
        assert recovered == 3
        again = await fresh.recover()  # rows are consumed by recovery
        assert again == 0, "a second recovery must not duplicate jobs"
        ids = [job.id for job in list(fresh.queue._queue) if isinstance(job, Job)]
        assert sorted(ids) == ["r1", "r2", "r3"]
        for job in fresh.queue._queue:
            if isinstance(job, Job):
                assert job.extra.get("recovered") is True
        assert await _status(database, "r1") == "queued", "row survives until the job runs"

    _run(scenario())


def test_restart_recovery_resets_running_and_purges_cancelled(database, quiet_errors):
    async def scenario():
        crashed = JobManager()
        crashed._persist = True
        await crashed.enqueue(_job("run1", "in-flight"))
        await crashed.enqueue(_job("can1", "cancelled"))
        await crashed.enqueue(_job("q1", "waiting"))
        # simulate the crash states directly in the durable rows
        await db_mod.db.mark_job_status("run1", "running")
        await db_mod.db.mark_job_status("can1", "cancelled")

        fresh = JobManager()
        fresh._persist = True
        recovered = await fresh.recover()
        ids = [job.id for job in fresh.queue._queue if isinstance(job, Job)]
        assert sorted(ids) == ["q1", "run1"], "in-flight re-queues, cancelled never does"
        assert recovered == 2
        assert await _status(database, "can1") is None, "cancelled rows are purged"
        assert await _status(database, "run1") == "running", (
            "recovery atomically claims the row (queued -> running); a "
            "process crash then re-queues it via reset_stale_jobs")

    _run(scenario())


def test_restart_recovery_drops_unreadable_payload(database, quiet_errors):
    async def scenario():
        crashed = JobManager()
        crashed._persist = True
        await crashed.enqueue(_job("good1", "fine"))

        def work(conn):
            conn.execute(
                "INSERT OR REPLACE INTO job_queue (id, payload, status, created_at, updated_at) "
                "VALUES ('bad1', ?, 'queued', datetime('now'), datetime('now'))",
                ("{not json at all",))
        await database._run(work)

        fresh = JobManager()
        fresh._persist = True
        recovered = await fresh.recover()
        ids = [job.id for job in fresh.queue._queue if isinstance(job, Job)]
        assert ids == ["good1"], "the unreadable row is dropped, the good one survives"
        assert recovered == 1
        assert await _status(database, "bad1") is None

    _run(scenario())


def test_failed_job_is_durably_failed_and_never_requeued(database, quiet_errors):
    async def scenario():
        mgr = JobManager()
        mgr._persist = True
        mgr._started = True  # no real workers; we execute by hand

        failing = _job("f1", "boom")
        ok = _job("s1", "fine")
        for j in (failing, ok):
            await mgr.enqueue(j)

        async def fake_episode(job):
            if job.id == "f1":
                raise RuntimeError("download exploded")
        mgr._run_episode = fake_episode

        await mgr._execute(failing)
        await mgr._execute(ok)
        assert mgr.stats["failed"] == 1 and mgr.stats["done"] == 1
        assert await _status(database, "f1") == "failed"
        assert await _status(database, "s1") is None, "successful job's row is dropped"

        fresh = JobManager()
        fresh._persist = True
        assert await fresh.recover() == 0, "a failed job must never come back after restart"
        assert await _status(database, "f1") == "failed"

    _run(scenario())


# ------------------------------------------------------------------ concurrency
def test_failing_job_does_not_block_or_corrupt_concurrent_jobs(database, quiet_errors):
    async def scenario():
        mgr = JobManager()
        mgr._persist = True
        mgr._run_episode_order = []

        jobs = []
        for i in range(4):
            job = _job(f"c{i}", f"T-{i}")
            jobs.append(job)
            await mgr.enqueue(job)

        async def fake_episode(job):
            await asyncio.sleep(0.01)
            mgr._run_episode_order.append(job.id)
            if job.id == "c2":
                raise RuntimeError("only this job fails")
        mgr._run_episode = fake_episode

        await asyncio.gather(*(mgr._execute(j) for j in jobs))
        assert mgr.stats["done"] == 3
        assert mgr.stats["failed"] == 1
        assert sorted(mgr._run_episode_order) == ["c0", "c1", "c2", "c3"], \
            "every job ran exactly once despite one failure"
        assert await _status(database, "c2") == "failed"
        for jid in ("c0", "c1", "c3"):
            assert await _status(database, jid) is None

    _run(scenario())


def test_worker_loop_survives_a_failure_and_keeps_draining(database, quiet_errors):
    async def scenario():
        mgr = JobManager()
        mgr._persist = True

        async def fake_episode(job):
            if job.id == "f1":
                raise RuntimeError("boom")
        mgr._run_episode = fake_episode

        await mgr.enqueue(_job("f1", "dies"))
        await mgr.enqueue(_job("after", "runs later"))
        mgr.start(workers=1)
        deadline = asyncio.get_event_loop().time() + 5
        while (mgr.stats["done"] + mgr.stats["failed"]) < 2:
            assert asyncio.get_event_loop().time() < deadline, "workers stalled"
            await asyncio.sleep(0.02)
        assert mgr.stats["done"] == 1 and mgr.stats["failed"] == 1
        assert mgr.queue_size() == 0
        await mgr.stop()

    _run(scenario())


def test_recovered_job_payload_preserves_every_field(database, quiet_errors):
    async def scenario():
        crashed = JobManager()
        crashed._persist = True
        job = Job(kind="episode", user_id=7, chat_id=42, title="Frieren",
                  season="2", episode="9", url="https://x/v.mp4",
                  source="arena", qualities=["1080p", "720p"],
                  synopsis="A tale.", genres=["fantasy"], score=9.1,
                  year=2024, audio="Japanese", announce=False,
                  encode=True, id="full1")
        job.extra["origin_msg"] = 555
        await crashed.enqueue(job)

        fresh = JobManager()
        fresh._persist = True
        await fresh.recover()
        got = [j for j in fresh.queue._queue if isinstance(j, Job)][0]
        assert (got.user_id, got.chat_id, got.title) == (7, 42, "Frieren")
        assert (got.season, got.episode, got.url, got.source) == ("2", "9", "https://x/v.mp4", "arena")
        assert got.qualities == ["1080p", "720p"]
        assert (got.synopsis, got.genres, got.score, got.year) == ("A tale.", ["fantasy"], 9.1, 2024)
        assert got.audio == "Japanese" and got.announce is False and got.encode is True
        assert got.extra.get("origin_msg") == 555
        assert got.extra.get("recovered") is True

    _run(scenario())
