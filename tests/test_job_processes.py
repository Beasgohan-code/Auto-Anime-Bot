"""Job-scoped subprocess termination (audit A3) + manager cancel API.

Cancelling one job must never terminate another job's download/encode
processes, and the manager must support cancelling a single active or
queued job.
"""
import asyncio

import pytest

from autoanime.services import encoder, engines
from autoanime.services.jobs import Job, JobManager


class FakeProc:
    def __init__(self):
        self.terminated = False
        self.killed = False

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True


@pytest.fixture(autouse=True)
def _clean_registries():
    engines.terminate_all()
    encoder.terminate_all()
    yield
    engines.terminate_all()
    encoder.terminate_all()


def test_engines_register_is_job_scoped():
    pa, pb = FakeProc(), FakeProc()
    engines.register_process(pa, job_id="job-a")
    engines.register_process(pb, job_id="job-b")
    assert engines.terminate_job("job-a") == 1
    assert pa.terminated and not pa.killed
    assert not pb.terminated, "cancelling job-a must not touch job-b's process"
    assert engines.terminate_job("job-a") == 0, "bucket must be pruned after termination"


def test_engines_untagged_procs_still_work():
    p = FakeProc()
    engines.register_process(p)
    engines.unregister_process(p)
    assert engines.terminate_all() == 0


def test_engines_unregister_removes_from_job_bucket():
    p = FakeProc()
    engines.register_process(p, job_id="job-a")
    engines.unregister_process(p, job_id="job-a")
    assert engines.terminate_job("job-a") == 0


def test_engines_terminate_all_kills_everything():
    pa, pb = FakeProc(), FakeProc()
    engines.register_process(pa, job_id="job-a")
    engines.register_process(pb)  # legacy untagged registration
    assert engines.terminate_all() == 2
    assert pa.terminated and pb.terminated


def test_encoder_register_is_job_scoped():
    pa, pb = FakeProc(), FakeProc()
    encoder.register_process(pa, job_id="job-a")
    encoder.register_process(pb, job_id="job-b")
    assert encoder.terminate_job("job-b") == 1
    assert pb.terminated
    assert not pa.terminated


def test_download_passes_job_id_to_engines():
    seen = {}

    def fake_engine(url, dest, headers, progress_q, sample_secs, max_bytes, **kw):
        seen.update(kw)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x")
        return {"path": str(dest), "bytes": 1}

    original = dict(engines._ENGINES)
    engines._ENGINES.clear()
    engines._ENGINES["http"] = fake_engine
    try:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            res = engines.download("https://example.com/v.mp4", td, "v.mp4", job_id="job-42")
        assert res["ok"]
        assert seen.get("job_id") == "job-42", "download() must forward job_id to engines"
    finally:
        engines._ENGINES.clear()
        engines._ENGINES.update(original)


def _run(coro):
    return asyncio.run(coro)


def test_manager_cancel_active_job_only_terminates_its_procs():
    async def scenario():
        mgr = JobManager()
        pa, pb = FakeProc(), FakeProc()
        engines.register_process(pa, job_id="job-a")
        engines.register_process(pb, job_id="job-b")

        started = asyncio.Event()

        async def slow_episode(job):
            started.set()
            await asyncio.sleep(30)

        mgr._run_episode = slow_episode
        job = Job(kind="episode", user_id=1, chat_id=1, title="T", id="job-a")
        mgr.queue.put_nowait(job)
        mgr.workers.append(asyncio.create_task(mgr._worker()))
        await asyncio.wait_for(started.wait(), timeout=2)

        assert await mgr.cancel_job("job-a") is True
        await asyncio.sleep(0.2)

        assert job.cancelled is True
        assert pa.terminated, "cancelled job's own process must be terminated"
        assert not pb.terminated, "another job's process must survive"
        assert mgr.stats.get("cancelled", 0) >= 1
        assert mgr.active.get("job-a") is None

        mgr.workers[0].cancel()
        await asyncio.gather(mgr.workers[0], return_exceptions=True)

    _run(scenario())


def test_manager_cancel_queued_job_skips_execution():
    async def scenario():
        mgr = JobManager()
        ran = []

        async def spy_episode(job):
            ran.append(job.id)
            await asyncio.sleep(0.05)

        mgr._run_episode = spy_episode
        job = Job(kind="episode", user_id=1, chat_id=1, title="Q", id="job-q")
        # nothing consumes the queue yet — job stays queued
        mgr.queue.put_nowait(job)
        assert await mgr.cancel_job("job-q") is True
        assert job.cancelled is True

        # worker picks it up, sees the cancel flag and skips the work
        mgr.workers.append(asyncio.create_task(mgr._worker()))
        await asyncio.sleep(0.3)
        assert "job-q" not in ran, "cancelled queued job must not run"
        mgr.workers[0].cancel()
        await asyncio.gather(mgr.workers[0], return_exceptions=True)

    _run(scenario())


def test_manager_cancel_unknown_job_returns_false():
    async def scenario():
        mgr = JobManager()
        assert await mgr.cancel_job("nope") is False

    _run(scenario())


def test_manager_cancel_all_hits_every_job():
    async def scenario():
        mgr = JobManager()
        started = asyncio.Event()

        async def slow(job):
            started.set()
            await asyncio.sleep(30)

        mgr._run_episode = slow
        job = Job(kind="episode", user_id=1, chat_id=1, title="A", id="job-x")
        job2 = Job(kind="episode", user_id=1, chat_id=1, title="B", id="job-y")
        mgr.queue.put_nowait(job)
        mgr.queue.put_nowait(job2)
        mgr.workers.append(asyncio.create_task(mgr._worker()))
        await asyncio.wait_for(started.wait(), timeout=2)

        assert await mgr.cancel_all() == 2
        await asyncio.sleep(0.3)
        assert job.cancelled and job2.cancelled
        mgr.workers[0].cancel()
        await asyncio.gather(mgr.workers[0], return_exceptions=True)

    _run(scenario())
