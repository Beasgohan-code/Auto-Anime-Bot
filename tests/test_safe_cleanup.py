"""Safe workdir cleanup lifecycle (audit A4).

The work directory must never be deleted while background work for the
job is still running; cleanup must be deferred and retried instead.
"""
import asyncio
import tempfile
from pathlib import Path

import pytest

from autoanime.services import jobs as jobs_mod
from autoanime.services.jobs import Job, JobManager


def _run(coro):
    return asyncio.run(coro)


def test_cleanup_removes_dir_when_futures_done():
    async def scenario():
        with tempfile.TemporaryDirectory() as base:
            workdir = Path(base) / "work"
            workdir.mkdir()
            (workdir / "file.txt").write_text("x")
            mgr = JobManager()
            job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-ok")
            job.extra["futures"] = []
            await mgr._safe_cleanup(job, workdir)
            assert not workdir.exists(), "finished work dir should be removed"

    _run(scenario())


def test_cleanup_defers_when_future_still_running():
    async def scenario():
        with tempfile.TemporaryDirectory() as base:
            workdir = Path(base) / "work"
            workdir.mkdir()
            (workdir / "file.txt").write_text("x")
            mgr = JobManager()
            job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-busy")

            async def stubborn():
                # executor threads cannot be cancelled — simulate one that
                # ignores cancellation and keeps running
                try:
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    await asyncio.sleep(30)

            fut = asyncio.ensure_future(stubborn())
            job.extra["futures"] = [fut]
            await mgr._safe_cleanup(job, workdir, wait_secs=0.05,
                                    retry_delays=(0.05, 0.05))
            assert workdir.exists(), "must NOT delete a workdir still in use"
            assert "job-busy" in jobs_mod._PENDING_CLEANUPS
            assert mgr.stats.get("cleanup_deferred", 0) >= 1
            fut.cancel()
            await asyncio.gather(fut, return_exceptions=True)
            # let the retry task finish
            await asyncio.sleep(0.3)

    _run(scenario())


def test_cleanup_retry_removes_dir_once_future_finishes():
    async def scenario():
        with tempfile.TemporaryDirectory() as base:
            workdir = Path(base) / "work"
            workdir.mkdir()
            mgr = JobManager()
            job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-late")
            done = asyncio.Event()

            async def finishing_soon():
                # ignores cancellation (like an executor thread) but finishes
                # once the work is done
                try:
                    await asyncio.sleep(30)
                except asyncio.CancelledError:
                    await done.wait()

            fut = asyncio.ensure_future(finishing_soon())
            job.extra["futures"] = [fut]
            await mgr._safe_cleanup(job, workdir, wait_secs=0.05,
                                    retry_delays=(0.05, 0.05))
            assert workdir.exists()
            done.set()  # the future finishes during the retry window
            await asyncio.sleep(0.3)
            assert not workdir.exists(), "retry must finish the cleanup"
            assert "job-late" not in jobs_mod._PENDING_CLEANUPS
            fut.cancel()
            await asyncio.gather(fut, return_exceptions=True)

    _run(scenario())


def test_cleanup_honours_keep_source():
    async def scenario():
        import config
        with tempfile.TemporaryDirectory() as base:
            workdir = Path(base) / "work"
            workdir.mkdir()
            mgr = JobManager()
            job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-keep")
            old = config.KEEP_SOURCE_AFTER_ENCODE
            config.KEEP_SOURCE_AFTER_ENCODE = True
            try:
                await mgr._safe_cleanup(job, workdir)
            finally:
                config.KEEP_SOURCE_AFTER_ENCODE = old
            assert workdir.exists(), "KEEP_SOURCE_AFTER_ENCODE must keep the dir"

    _run(scenario())


def test_cleanup_terminates_only_this_jobs_procs():
    async def scenario():
        from autoanime.services import engines
        with tempfile.TemporaryDirectory() as base:
            workdir = Path(base) / "work"
            workdir.mkdir()
            mgr = JobManager()
            job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-c")

            class P:
                def __init__(self):
                    self.terminated = False

                def terminate(self):
                    self.terminated = True

                def kill(self):
                    pass

            mine, other = P(), P()
            engines.register_process(mine, job_id="job-c")
            engines.register_process(other, job_id="other-job")
            try:
                await mgr._safe_cleanup(job, workdir)
                assert mine.terminated, "cleanup must stop the job's own subprocesses"
                assert not other.terminated
            finally:
                engines.terminate_all()

    _run(scenario())
