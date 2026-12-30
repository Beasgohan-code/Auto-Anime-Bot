"""Job pipeline: download → encode 5 qualities → thumbnail → upload → publish.

One JobManager consumes a queue with WORKERS concurrent workers.
"""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import re
import secrets
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

import config
from autoanime import db as db_module
from autoanime.services import anilist, manga as manga_service, user_session
from autoanime.services.channels import channel_link
from autoanime.services.downloader import copy_stored_file, file_id_of, upload_media
from autoanime.services.encoder import (
    active_qualities, encode_video, get_profile, make_thumbnail,
    probe_media, quality_index,
)
from autoanime.ui.cards import done_card, error_card, progress_card, simple_card, encode_engine_card
from autoanime.ui.keys import btn, kb, DANGER, PRIMARY, SUCCESS
from autoanime.ui.send import LivePanel, send_card
from autoanime.ui.templates import (
    DIVIDER, episode_caption, episode_card_buttons, make_ep_key,
)
from autoanime.utils.formatting import (
    escape, fmt_eta, human_size, human_time, progress_bar, sanitize_filename, truncate,
)

log = logging.getLogger("autoanime.jobs")
db = db_module.db

VIDEO_EXTS = (".mkv", ".mp4", ".m4v", ".ts", ".webm", ".avi")


def _engine_label(name: str | None) -> str:
    if not name:
        return "auto"
    from autoanime.services.engines import ENGINE_LABELS
    return ENGINE_LABELS.get(str(name), str(name))


def cards_simple_warning(detail: str) -> str:
    return simple_card(
        "⚠️ User session needed",
        f"<p>{detail}</p>"
        "<p>Falling back to the main channel for this job. "
        "Add <code>SESSION</code> to enable mapped/separate channel uploads.</p>")


@dataclass
class Job:
    kind: str                      # episode | torrent | manga | tube
    user_id: int
    chat_id: int
    title: str = ""
    season: str = "1"
    episode: str = "1"
    url: str = ""
    source: str = ""               # anime provider id / manga source id / "rss"
    qualities: list[str] = field(default_factory=list)
    synopsis: str = ""
    genres: list[str] = field(default_factory=list)
    score: float | int | None = None
    year: str | int | None = None
    audio: str = "Japanese"
    announce: bool = True
    extra: dict = field(default_factory=dict)
    cancelled: bool = False
    id: str = field(default_factory=lambda: secrets.token_hex(4))
    encode: bool | None = None        # None = follow the encoding policy


def _drain_dl(q: "queue.Queue", state: dict) -> None:
    while True:
        try:
            ev = q.get_nowait()
        except queue.Empty:
            return
        if not isinstance(ev, dict):
            continue
        if ev.get("percent"):
            m = re.search(r"([\d.]+)", str(ev["percent"]))
            if m:
                try:
                    state["percent"] = float(m.group(1))
                except ValueError:
                    pass
        if ev.get("speed"):
            state["speed"] = str(ev["speed"])
        if ev.get("status"):
            state["status"] = str(ev["status"])
        if ev.get("finished") and ev.get("filename"):
            state["file"] = ev["filename"]
            state["percent"] = 100.0
        if ev.get("error"):
            state["error"] = str(ev["error"])
        if ev.get("engine"):
            state["engine"] = str(ev["engine"])


def _drain_enc(q: "queue.Queue", state: dict) -> None:
    while True:
        try:
            ev = q.get_nowait()
        except queue.Empty:
            return
        if ev.get("percent") is not None:
            state["percent"] = float(ev["percent"])
        if ev.get("speed"):
            state["speed"] = str(ev["speed"])


def _find_video(workdir: Path) -> str | None:
    files = [p for p in workdir.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
    if not files:
        return None
    files.sort(key=lambda p: p.stat().st_size, reverse=True)
    return str(files[0])


async def _should_encode(job) -> bool:
    """Whether this job must be encoded (owner-only by default)."""
    try:
        from autoanime.services import encoding_policy
        return await encoding_policy.should_encode(job)
    except Exception as exc:  # noqa: BLE001
        log.warning("encoding policy failed for %s: %s", getattr(job, "id", "?"), exc)
        return False


def _jsonable(value) -> bool:
    """True when a value can be written to the persistent job queue."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return True
    if isinstance(value, (list, tuple)):
        return all(_jsonable(v) for v in value)
    if isinstance(value, dict):
        return all(isinstance(k, str) and _jsonable(v) for k, v in value.items())
    return False


# Work dirs whose cleanup could not be confirmed (see JobManager._safe_cleanup).
_PENDING_CLEANUPS: dict[str, dict] = {}


def _verify_upload_response(msg) -> tuple[int, str | None]:
    """Validate a Telegram upload response before it is trusted.

    Returns (message_id, file_id). Raises ValueError when the response is
    unusable — a quality may never be marked available on an unverifiable
    upload.
    """
    if msg is None:
        raise ValueError("upload returned no message")
    mid = int(getattr(msg, "id", 0) or 0)
    if mid <= 0:
        raise ValueError("upload response has no message id")
    fid = None
    for attr in ("video", "document", "animation", "audio"):
        media = getattr(msg, attr, None)
        if media is not None:
            fid = getattr(media, "file_id", None)
            break
    return mid, fid


def _uploaded_quality_keys(rows: list[dict]) -> list[str]:
    """The quality keys that really landed (verified upload + storage row)."""
    return [r["key"] for r in rows if r.get("ok") and r.get("key")]


def _check_disk(workdir: Path, min_mb: int | None = None) -> None:
    """Refuse to start work when disk space is critically low."""
    try:
        free = shutil.disk_usage(workdir).free
    except Exception:  # noqa: BLE001
        return
    need = ((min_mb if min_mb is not None else config.MIN_FREE_MB)) * 1024 * 1024
    if free < need:
        raise RuntimeError(
            f"low disk space: {free / 1048576:.0f} MB free, "
            f"need {need / 1048576:.0f} MB (MIN_FREE_MB)")


class JobManager:
    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue()
        self.workers: list[asyncio.Task] = []
        self.client = None
        self.active: dict[str, Job] = {}
        self.recent: dict[str, Job] = {}
        self.stats = {"done": 0, "failed": 0, "queued": 0,
                      "cancelled": 0, "persist_errors": 0, "cleanup_deferred": 0}
        self._run_tasks: dict[str, asyncio.Task] = {}
        self._started = False
        self._persist = True

    def attach(self, client) -> None:
        self.client = client

    def start(self, workers: int | None = None) -> None:
        if self._started:
            return
        self._started = True
        for _ in range(max(1, workers or config.MAX_CONCURRENT_JOBS)):
            self.workers.append(asyncio.create_task(self._worker()))
        log.info("job workers started: %d", len(self.workers))

    async def stop(self) -> None:
        for w in self.workers:
            w.cancel()
        if self.workers:
            await asyncio.gather(*self.workers, return_exceptions=True)
        self.workers.clear()
        self._started = False

    async def enqueue(self, job: Job) -> str:
        job.qualities = job.qualities or [p.key for p in active_qualities()]
        self.stats["queued"] += 1
        await self._persist_job(job)
        await self.queue.put(job)
        log.info("queued %s job %s: %s E%s", job.kind, job.id, job.title, job.episode)
        return job.id

    # ------------------------------------------------------- crash-safe queue
    async def _persist_job(self, job: Job) -> bool:
        """Write a queued job to the database so a restart does not lose it.

        Returns False — and flags the job + alerts the owner — when the
        write fails, so callers never present a memory-only job as durably
        queued.
        """
        if not self._persist:
            return True
        try:
            from autoanime import db as db_module
            payload = json.dumps({
                "kind": job.kind,
                "user_id": job.user_id,
                "chat_id": job.chat_id,
                "title": job.title,
                "season": job.season,
                "episode": job.episode,
                "url": job.url,
                "source": job.source,
                "qualities": job.qualities,
                "synopsis": job.synopsis,
                "genres": job.genres,
                "score": job.score,
                "year": job.year,
                "audio": job.audio,
                "announce": job.announce,
                "extra": {k: v for k, v in (job.extra or {}).items() if _jsonable(v)},
                "encode": job.encode,
            }, ensure_ascii=False)
            await db_module.db.save_queued_job(job.id, payload)
            return True
        except Exception as exc:  # noqa: BLE001
            self.stats["persist_errors"] += 1
            job.extra["persist_failed"] = True
            log.warning("could not persist job %s: %s", job.id, exc)
            try:
                from autoanime.services.errorlog import report_error
                await report_error("Queue persistence failed", exc,
                                   context={"Job id": job.id, "Title": job.title,
                                            "Note": "job is memory-only until restart"})
            except Exception:  # noqa: BLE001
                pass
            return False

    async def _mark_persisted(self, job: Job, status: str) -> bool:
        if not self._persist:
            return True
        try:
            from autoanime import db as db_module
            await db_module.db.mark_job_status(job.id, status)
            return True
        except Exception as exc:  # noqa: BLE001
            self.stats["persist_errors"] += 1
            log.warning("could not update job %s (%s): %s", job.id, status, exc)
            return False

    async def _drop_persisted(self, job: Job) -> bool:
        if not self._persist:
            return True
        try:
            from autoanime import db as db_module
            await db_module.db.drop_queued_job(job.id)
            return True
        except Exception as exc:  # noqa: BLE001
            self.stats["persist_errors"] += 1
            log.warning("could not drop job %s: %s", job.id, exc)
            return False

    async def recover(self) -> int:
        """Re-queue jobs that were waiting when the process died.

        Called once at start-up: jobs that were still queued are put back on
        the queue, jobs that were in flight are restarted from the beginning.
        Returns how many jobs were recovered.
        """
        try:
            from autoanime import db as db_module
            stale = await db_module.db.reset_stale_jobs()
            if stale:
                log.info("restart recovery: %d job(s) were in flight and were re-queued", stale)
            rows = await db_module.db.list_queued_jobs("queued")
            cancelled_rows = await db_module.db.list_queued_jobs("cancelled")
        except Exception as exc:  # noqa: BLE001
            log.warning("restart recovery failed: %s", exc)
            return 0
        for row in cancelled_rows:
            # a cancelled job stays cancelled across restarts — purge the
            # durable row instead of ever re-queueing it
            await self._drop_persisted_row(row.get("id", ""))
        if cancelled_rows:
            log.info("restart recovery: dropped %d cancelled job row(s)",
                     len(cancelled_rows))
        # rows already handed to THIS process (double recovery must not
        # duplicate jobs into the in-memory queue)
        present = {job.id for job in list(self.queue._queue) if isinstance(job, Job)}
        present |= set(self.active)
        recovered = 0
        for row in rows:
            try:
                data = json.loads(row["payload"])
            except Exception as exc:  # noqa: BLE001
                log.warning("dropping unreadable job %s: %s", row.get("id"), exc)
                await self._drop_persisted_row(row.get("id", ""))
                continue
            row_id = str(row.get("id") or "")
            if row_id in present:
                continue
            # atomic claim (queued -> running): a second manager — or a
            # second recovery pass — can never take the same row
            claimed = await db_module.db.claim_queued_job(row_id)
            if claimed is None:
                continue
            job = Job(
                kind=data.get("kind", "episode"),
                user_id=int(data.get("user_id") or 0),
                chat_id=int(data.get("chat_id") or 0),
                title=data.get("title", ""),
                season=data.get("season", "1"),
                episode=data.get("episode", "1"),
                url=data.get("url", ""),
                source=data.get("source", ""),
                qualities=list(data.get("qualities") or []),
                synopsis=data.get("synopsis", ""),
                genres=list(data.get("genres") or []),
                score=data.get("score"),
                year=data.get("year"),
                audio=data.get("audio", "Japanese"),
                announce=bool(data.get("announce", True)),
                extra=dict(data.get("extra") or {}),
                id=row_id or secrets.token_hex(4),
                encode=data.get("encode"),
            )
            job.extra["recovered"] = True
            self.stats["queued"] += 1
            await self.queue.put(job)
            recovered += 1
            log.info("restart recovery: re-queued %s job %s (%s E%s)",
                     job.kind, job.id, job.title, job.episode)
        if recovered:
            log.info("restart recovery: %d job(s) restored", recovered)
        return recovered

    async def _drop_persisted_row(self, job_id: str) -> None:
        try:
            from autoanime import db as db_module
            await db_module.db.drop_queued_job(job_id)
        except Exception:  # noqa: BLE001
            pass

    def queue_size(self) -> int:
        return self.queue.qsize() + len(self.active)

    async def _worker(self) -> None:
        while True:
            job = await self.queue.get()
            self.active[job.id] = job
            await self._mark_persisted(job, "running")
            run_task = asyncio.create_task(self._execute(job))
            self._run_tasks[job.id] = run_task
            try:
                await run_task
            except asyncio.CancelledError:
                if run_task.cancelled():
                    # this JOB was cancelled (cancel_job) — _execute already
                    # handled it; the worker loop itself must survive
                    pass
                else:
                    # the WORKER was cancelled (shutdown) — stop this job too
                    if not run_task.done():
                        run_task.cancel()
                        await asyncio.gather(run_task, return_exceptions=True)
                    raise
            except Exception:  # noqa: BLE001
                pass  # _execute handles its own failures; keep the worker alive
            finally:
                self._run_tasks.pop(job.id, None)
                self.active.pop(job.id, None)
                self._remember(job)
                self.queue.task_done()

    async def _execute(self, job: Job) -> None:
        """Run one job in its own task so it can be cancelled in isolation."""
        job.extra.setdefault("_t0", time.monotonic())
        if job.cancelled:
            # cancelled while still queued — skip the work entirely
            self.stats["cancelled"] += 1
            await self._drop_persisted(job)
            await self._notify_cancelled(job)
            return
        try:
            if job.kind == "manga":
                await self._run_manga(job)
            else:
                await self._run_episode(job)
            self.stats["done"] += 1
            await self._drop_persisted(job)
        except asyncio.CancelledError:
            await self._on_cancelled(job)
            raise
        except Exception as exc:  # noqa: BLE001
            self.stats["failed"] += 1
            log.exception("job %s failed: %s", job.id, exc)
            await self._mark_persisted(job, "failed")
            await self._fail(job, str(exc) or type(exc).__name__)
            try:
                from autoanime.services.errorlog import report_error
                await report_error(
                    "Job failed", exc,
                    context={"Job": f"{job.title} — {job.kind} "
                                    f"E{job.episode}",
                             "Kind": job.kind, "Job id": job.id,
                             "Chat": job.chat_id, "User": job.user_id},
                    chat_id=job.chat_id)
            except Exception:  # noqa: BLE001
                pass

    async def _on_cancelled(self, job: Job) -> None:
        """A RUNNING job was cancelled — stop ONLY this job's processes."""
        job.cancelled = True
        self.stats["cancelled"] += 1
        for mod_name in ("engines", "encoder"):
            try:
                import importlib
                mod = importlib.import_module(f"autoanime.services.{mod_name}")
                mod.terminate_job(job.id)
            except Exception:  # noqa: BLE001
                pass
        if (job.extra or {}).get("cancel_reason") == "user":
            await self._drop_persisted(job)      # user cancel → do not recover
        else:
            await self._mark_persisted(job, "queued")  # shutdown → recoverable
        await self._notify_cancelled(job)

    async def _notify_cancelled(self, job: Job) -> None:
        if not self.client:
            return
        try:
            label = job.title + (
                f" — Episode {job.episode}" if job.kind != "manga" else "")
            text = simple_card(
                "⏹️ Job cancelled",
                f"<p><b>{escape(label)}</b></p>"
                "<p>The job was stopped. Other queued jobs were not affected.</p>")
            await send_card(self.client, job.chat_id, text,
                            kb([btn("🏠 Home", "home", style=PRIMARY)]))
        except Exception:  # noqa: BLE001
            pass

    async def _register_upload(self, job: Job, ep_key: str, prof, e: dict,
                               msg, via: str, store_chat: int) -> dict:
        """Verify the upload response and persist the storage row.

        The quality only counts as available when BOTH the Telegram
        response is valid AND the file row write succeeded.
        """
        idx = quality_index(prof.key)
        try:
            msg_id, fid = _verify_upload_response(msg)
        except ValueError as exc:
            return {"label": prof.label, "key": prof.key, "ok": False,
                    "error": str(exc), "via": via}
        try:
            await db_module.db.save_file(ep_key, str(idx), store_chat, msg_id,
                                         fid, e.get("size") or 0)
        except Exception as exc:  # noqa: BLE001
            self.stats["persist_errors"] += 1
            log.warning("db.save_file failed for %s q%s: %s", ep_key, idx, exc)
            (job.extra.setdefault("warnings", [])).append(
                f"{prof.label}: uploaded but not indexed (storage write failed)")
            return {"label": prof.label, "key": prof.key, "ok": False,
                    "error": "uploaded but not indexed (storage write failed)",
                    "via": via}
        return {"label": prof.label, "key": prof.key, "ok": True,
                "size": e.get("size") or 0, "via": via}

    def get_job(self, job_id: str):
        """One job by id — active or still queued — or None."""
        job = self.active.get(job_id)
        if job is not None:
            return job
        for item in self._queued_items():
            if isinstance(item, Job) and item.id == job_id:
                return item
        return None

    def jobs_for_user(self, user_id: int) -> list:
        """This user's active + queued jobs (ownership-scoped)."""
        mine = [j for j in list(self.active.values()) if j.user_id == user_id]
        seen = {j.id for j in mine}
        for item in self._queued_items():
            if isinstance(item, Job) and item.user_id == user_id and item.id not in seen:
                mine.append(item)
                seen.add(item.id)
        return mine

    def _queued_items(self) -> list:
        """Snapshot of jobs still waiting in the queue (best effort)."""
        try:
            return list(self.queue._queue)  # noqa: SLF001 — no public snapshot API
        except Exception:  # noqa: BLE001
            return []

    async def cancel_job(self, job_id: str) -> bool:
        """Cancel ONE job (active or queued). Other jobs are never touched.

        Returns True when a matching job was found and marked for cancel.
        """
        job = self.active.get(job_id)
        if job is not None:
            job.cancelled = True
            job.extra["cancel_reason"] = "user"
            # durable cancel state FIRST: restart recovery only re-queues
            # 'queued' rows and reset_stale_jobs only touches 'running'
            # rows, so a persisted 'cancelled' row can never resurrect
            await self._mark_persisted(job, "cancelled")
            task = self._run_tasks.get(job_id)
            if task and not task.done():
                task.cancel()
            return True
        for item in self._queued_items():
            if isinstance(item, Job) and item.id == job_id:
                item.cancelled = True
                item.extra["cancel_reason"] = "user"
                # same durable write — a restart before a worker picks the
                # job up must not resurrect it (this was the reported bug)
                await self._mark_persisted(item, "cancelled")
                return True
        return False

    async def cancel_all(self) -> int:
        """Explicit owner-only action: cancel every active and queued job."""
        count = 0
        for job_id, task in list(self._run_tasks.items()):
            job = self.active.get(job_id)
            if job is not None:
                job.cancelled = True
                job.extra["cancel_reason"] = "user"
                await self._mark_persisted(job, "cancelled")
            if task and not task.done():
                task.cancel()
            count += 1
        for item in self._queued_items():
            if isinstance(item, Job) and not item.cancelled:
                item.cancelled = True
                item.extra["cancel_reason"] = "user"
                await self._mark_persisted(item, "cancelled")
                count += 1
        return count

    def _remember(self, job: Job) -> None:
        """Keep a bounded history of finished jobs so the owner can act on them."""
        try:
            from autoanime.services.encoding_policy import RECENT_JOBS
        except Exception:  # noqa: BLE001
            RECENT_JOBS = 40
        self.recent[job.id] = job
        while len(self.recent) > RECENT_JOBS:
            self.recent.pop(next(iter(self.recent)), None)

    def recent_jobs(self, limit: int = 8) -> list[Job]:
        """The most recently finished jobs (newest first)."""
        return list(reversed(list(self.recent.values())))[:limit]

    async def _fail(self, job: Job, error: str) -> None:
        text = (
            error_card(
                "Job failed",
                f"{job.title} — Episode {job.episode}",
                hint="Tap 🏠 and search again — the source may be temporarily "
                     "unavailable. Your other jobs were not affected.")
            + f"<blockquote>{escape(error[:400])}</blockquote>"
        )
        if self.client:
            await send_card(self.client, job.chat_id, text,
                            kb([btn("🏠 Home", "home", style=PRIMARY)]))
            if config.LOG_CHANNEL and config.LOG_CHANNEL != job.chat_id:
                await send_card(self.client, config.LOG_CHANNEL,
                                f"<b>❌ Failed</b> — {escape(job.title)} E{escape(job.episode)}: <code>{escape(error[:300])}</code>")

    async def _delayed_delete(self, chat_id: int, message_id: int, secs: int) -> None:
        await asyncio.sleep(secs)
        try:
            await self.client.delete_messages(chat_id, message_id)
        except Exception:
            pass

    async def _safe_cleanup(self, job: Job, workdir: Path, *,
                            wait_secs: float | None = None,
                            retry_delays: tuple[float, ...] = (60.0, 120.0, 300.0, 600.0)) -> None:
        """Stop this job's subprocesses, wait for its background work, then
        remove the work dir.

        A work dir that is still in use is NEVER deleted — cleanup is
        deferred and retried later; dirs that stay busy are reported to the
        owner instead of corrupting running work.
        """
        wait_secs = config.CLEANUP_WAIT_SECS if wait_secs is None else wait_secs
        futs = [f for f in list((job.extra or {}).get("futures", []))
                if asyncio.isfuture(f) and not f.done()]
        for mod_name in ("engines", "encoder"):
            try:
                import importlib
                mod = importlib.import_module(f"autoanime.services.{mod_name}")
                mod.terminate_job(job.id)
            except Exception:  # noqa: BLE001
                pass
        if futs:
            try:
                await asyncio.wait(futs, timeout=wait_secs)
            except Exception:  # noqa: BLE001
                pass
        running = [f for f in futs if not f.done()]
        if running:
            for f in running:
                f.cancel()
            try:
                await asyncio.wait(running, timeout=5.0)
            except Exception:  # noqa: BLE001
                pass
            running = [f for f in running if not f.done()]
        if running:
            self.stats["cleanup_deferred"] += 1
            _PENDING_CLEANUPS[job.id] = {"path": str(workdir), "attempts": 0}
            log.warning("cleanup deferred for job %s — %d background task(s) still running (%s)",
                        job.id, len(running), workdir)
            asyncio.create_task(self._retry_cleanup(job, workdir, running, retry_delays))
            return
        self._remove_workdir(job, workdir)

    def _remove_workdir(self, job: Job | None, workdir: Path) -> None:
        _PENDING_CLEANUPS.pop(job.id if job else "", None)
        if config.KEEP_SOURCE_AFTER_ENCODE:
            return
        try:
            shutil.rmtree(workdir)
        except Exception as exc:  # noqa: BLE001
            log.warning("workdir removal failed for job %s (%s): %s — best effort",
                        job.id if job else "?", workdir, exc)
            shutil.rmtree(workdir, ignore_errors=True)

    async def _retry_cleanup(self, job: Job, workdir: Path,
                             futs: list, delays: tuple[float, ...]) -> None:
        """Retry a deferred cleanup until the background work is done."""
        for delay in delays:
            await asyncio.sleep(delay)
            futs = [f for f in futs if asyncio.isfuture(f) and not f.done()]
            if not futs:
                self._remove_workdir(job, workdir)
                return
        _PENDING_CLEANUPS[job.id] = {"path": str(workdir), "attempts": len(delays),
                                     "abandoned": True}
        log.error("workdir cleanup abandoned for job %s — %s is still in use",
                  job.id, workdir)
        try:
            from autoanime.services.errorlog import report_error
            await report_error("Workdir cleanup abandoned",
                               f"{workdir} stayed busy after {len(delays)} retries; "
                               "the directory was kept to protect running work.",
                               context={"Job id": job.id, "Title": job.title})
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------------ render
    @staticmethod
    def _progress_kb(job: Job):
        """The progress card's button row: cancel THIS job (ownership is
        enforced in the callback)."""
        return kb([btn("⏹ Cancel job", f"jcancel:{job.id}", style=DANGER, raw=True)])

    @staticmethod
    def _progress_html(job: Job, stage: str, percent: float, rows: list[tuple[str, str]],
                       note: str | None = None, *, elapsed: float | None = None) -> str:
        is_video = job.kind in ("tube", "video")
        t0 = (job.extra or {}).get("_t0")
        if elapsed is None and isinstance(t0, (int, float)):
            elapsed = max(0.0, time.monotonic() - t0)
        base_rows = [
            ("🔞 Title" if is_video else "🎬 Title", escape(job.title)),
            ("🎞️ Video" if is_video else "🎞️ Episode",
             escape(job.title) if is_video else f"S{escape(job.season)} • E{escape(job.episode)}"),
            ("🏷️ Job", f"<code>{escape(str(job.id))}</code>"),
        ]
        try:
            pct = float(percent)
        except (TypeError, ValueError):
            pct = 0.0
        if elapsed and 5.0 <= pct <= 95.0:
            eta = max(1, int(elapsed / pct * (100.0 - pct)))
            base_rows.append(("⏱️ Elapsed / ETA", f"{int(elapsed)}s • ~{eta}s left"))
        warnings = (job.extra or {}).get("warnings") or []
        if warnings:
            base_rows.append(("⚠️ Warnings",
                              "<br/>".join(escape(str(w)) for w in warnings[-2:])))
        return progress_card(
            title=job.title, episode="Video" if is_video else job.episode, stage=stage,
            percent=max(0.0, min(100.0, percent)),
            rows=base_rows + rows, extra_note=note,
            episode_label="Video" if is_video else "Episode",
        )

    # --------------------------------------------------------------- acquire
    async def _acquire_stream(self, job: Job, workdir: Path, panel: LivePanel) -> tuple[str, dict]:
        from anime_sources import download_provider_episode

        dl_q: "queue.Queue" = queue.Queue()
        state = {"percent": 0.0, "status": "Starting download…", "speed": "", "file": None,
                 "error": None, "engine": ""}
        loop = asyncio.get_running_loop()

        def worker():
            try:
                ok = download_provider_episode(
                    job.url, workdir, dl_q, quality="auto",
                    name_override=job.title, season_override=job.season,
                    ep_num_override=job.episode, title_fallback=job.title,
                    ep_num_fallback=job.episode,
                )
                return {"ok": bool(ok)}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}

        future = loop.run_in_executor(None, worker)
        job.extra.setdefault("futures", []).append(future)
        while not future.done():
            _drain_dl(dl_q, state)
            html = self._progress_html(
                job, state["status"], state["percent"],
                [("📥 Download", f"{progress_bar(state['percent'])} {state['percent']:.0f}%"),
                 ("⚡ Speed", state["speed"] or "—"),
                 ("🚚 Engine", _engine_label(state.get("engine")))],
            )
            await panel.update(html)
            await asyncio.sleep(0.6)
        _drain_dl(dl_q, state)
        res = await future
        if not res.get("ok"):
            raise RuntimeError(state.get("error") or res.get("error") or "Download failed on every source")
        path = state.get("file") if state.get("file") and Path(state["file"]).exists() else _find_video(workdir)
        if not path:
            raise RuntimeError("Download finished but no video file was found")
        engine = state.get("engine") or "unknown"
        log.info("download engine winner for %s: %s", job.title, engine)
        return str(path), {"percent": 100.0, "engine": engine}

    async def _acquire_video(self, job: Job, workdir: Path, panel: LivePanel) -> str:
        """Upstream video vendor path: page URL → yt-dlp download."""
        from autoanime.services import video as video_service

        dl_q: "queue.Queue" = queue.Queue()
        state = {"percent": 0.0, "status": "Resolving video…", "speed": "", "file": None,
                 "error": None, "engine": ""}
        loop = asyncio.get_running_loop()

        def worker():
            try:
                res = video_service.download_video(job.url, workdir, dl_q,
                                                   title=job.extra.get("video_title") or job.title,
                                                   job_id=job.id)
                if res.get("ok"):
                    return res
                return {"ok": False, "error": res.get("error") or "yt-dlp download failed"}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}

        future = loop.run_in_executor(None, worker)
        job.extra.setdefault("futures", []).append(future)
        while not future.done():
            _drain_dl(dl_q, state)
            html = self._progress_html(
                job, state["status"], state["percent"],
                [("📥 Download", f"{progress_bar(state['percent'])} {state['percent']:.0f}%"),
                 ("⚡ Speed", state["speed"] or "—"),
                 ("🚚 Engine", _engine_label(state.get("engine"))),
                 ("🎞️ Vendor", job.source or "video")],
            )
            await panel.update(html)
            await asyncio.sleep(0.6)
        _drain_dl(dl_q, state)
        res = await future
        if not res.get("ok"):
            raise RuntimeError(state.get("error") or res.get("error") or "video download failed")
        path = res.get("file") or state.get("file") or video_service.find_video(workdir)
        if not path or not Path(path).exists():
            path = video_service.find_video(workdir)
        if not path:
            raise RuntimeError("Download finished but no video file was found")
        engine = res.get("engine") or state.get("engine") or "ytdlp"
        log.info("download engine winner for %s: %s", job.title, engine)
        return str(path), engine

    async def _acquire_tube(self, job: Job, workdir: Path, panel: LivePanel) -> str:
        """Tube path: resolve video page → yt-dlp download (site scraper or generic)."""
        from autoanime.services import tube as tube_service

        dl_q: "queue.Queue" = queue.Queue()
        state = {"percent": 0.0, "status": "Resolving tube stream…", "speed": "", "file": None,
                 "error": None, "engine": ""}
        loop = asyncio.get_running_loop()

        def worker():
            try:
                res = tube_service.download_tube(
                    job.url, workdir, dl_q, source_id=job.source or None,
                    job_id=job.id,
                )
                if res.get("ok"):
                    return res
                return {"ok": False, "error": res.get("error") or "yt-dlp download failed"}
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}

        future = loop.run_in_executor(None, worker)
        job.extra.setdefault("futures", []).append(future)
        while not future.done():
            _drain_dl(dl_q, state)
            html = self._progress_html(
                job, state["status"], state["percent"],
                [("📥 Download", f"{progress_bar(state['percent'])} {state['percent']:.0f}%"),
                 ("⚡ Speed", state["speed"] or "—"),
                 ("🚚 Engine", _engine_label(state.get("engine"))),
                 ("🌐 Tube", tube_service.source_name(job.source) if job.source else "generic")],
            )
            await panel.update(html)
            await asyncio.sleep(0.6)
        _drain_dl(dl_q, state)
        res = await future
        if not res.get("ok"):
            raise RuntimeError(state.get("error") or res.get("error") or "video download failed")
        path = res.get("file") or state.get("file") or _find_video(workdir)
        if not path or not Path(path).exists():
            path = _find_video(workdir)
        if not path:
            raise RuntimeError("Download finished but no video file was found")
        engine = res.get("engine") or state.get("engine") or "ytdlp"
        log.info("download engine winner for %s: %s", job.title, engine)
        return str(path), engine

    async def _acquire_torrent(self, job: Job, workdir: Path, panel: LivePanel) -> str:
        state = {"percent": 0.0, "status": "Starting torrent…", "speed": "", "file": None, "error": None}
        dl_q: "queue.Queue" = queue.Queue()
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, self._torrent_worker, job.url, workdir, dl_q)
        job.extra.setdefault("futures", []).append(future)
        while not future.done():
            _drain_dl(dl_q, state)
            await panel.update(self._progress_html(
                job, state["status"], state["percent"],
                [("🧲 Torrent", f"{progress_bar(state['percent'])} {state['percent']:.0f}%"),
                 ("⚡ Speed", state["speed"] or "—")],
            ))
            await asyncio.sleep(0.8)
        _drain_dl(dl_q, state)
        res = await future
        if not res.get("ok"):
            raise RuntimeError(res.get("error") or state.get("error") or "Torrent download failed")
        path = _find_video(workdir)
        if not path:
            raise RuntimeError("Torrent finished but no video file was found")
        return path

    @staticmethod
    def _torrent_worker(magnet: str, workdir: Path, q: "queue.Queue") -> dict:
        import shutil as _sh
        import subprocess as _sp
        aria2 = _sh.which(config.ARIA2C) or config.ARIA2C
        if not _sh.which(config.ARIA2C):
            return {"ok": False, "error": "aria2c is not installed (apt install aria2) — torrent downloads need it"}
        cmd = [
            aria2, f"--dir={workdir}", "--seed-time=0", "--bt-stop-timeout=180",
            "--summary-interval=2", "--console-log-level=notice",
            "--follow-torrent=mem", "--file-allocation=none",
            "--max-connection-per-server=16", "--split=16",
            magnet if (magnet.startswith("magnet:") or magnet.startswith("http")) else str(magnet),
        ]
        q.put({"status": "Downloading torrent…"})
        try:
            proc = _sp.Popen(cmd, stdout=_sp.PIPE, stderr=_sp.STDOUT, text=True, errors="ignore")
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
        tail = []
        for line in proc.stdout or []:
            line = line.strip()
            if not line:
                continue
            tail.append(line)
            if len(tail) > 10:
                tail.pop(0)
            m = re.search(r"\((\d+)%\)", line)
            if m:
                q.put({"percent": float(m.group(1))})
                ms = re.search(r"DL:([\d.]+[KMG]?i?B)", line)
                if ms:
                    q.put({"speed": ms.group(1) + "/s"})
            elif "SIZE/TOTAL" in line or "Download complete" in line or "download completed" in line.lower():
                q.put({"status": line[:90]})
        proc.wait()
        if proc.returncode != 0:
            return {"ok": False, "error": "aria2c failed: " + " | ".join(tail[-3:])[:300]}
        q.put({"percent": 100.0})
        return {"ok": True}

    # ------------------------------------------------------- channel target
    async def _notify_session_needed(self, job: Job, detail: str | None = None) -> None:
        """Tell the admin that a user session is required (once per job)."""
        target = config.LOG_CHANNEL or job.user_id
        text = cards_simple_warning(detail or user_session.missing_message())
        try:
            await send_card(self.client, target, text)
        except Exception as exc:  # noqa: BLE001
            log.debug("session notice failed: %s", exc)

    async def _resolve_target_channel(self, job: Job) -> dict | None:
        """Mapped channel for this title, or a per-anime channel via user session.

        Returns {"chat_id", "title", "link", "mapped", "session_upload"} or None
        when the job goes to the normal main/backup channel.
        """
        mapped = None
        try:
            mapped = await db.get_mapped_channel(job.title)
        except Exception as exc:  # noqa: BLE001
            log.warning("mapping lookup failed: %s", exc)
        if mapped:
            link = channel_link(mapped)
            return {
                "chat_id": int(mapped["chat_id"]),
                "title": mapped.get("title") or job.title,
                "link": link,
                "mapped": True,
                "session_upload": bool(config.SEPARATE_CHANNEL_UPLOAD and user_session.configured()),
            }
        if not config.SEPARATE_CHANNEL_UPLOAD:
            return None
        if not user_session.configured():
            log.warning("SEPARATE_CHANNEL_UPLOAD is ON but SESSION is missing — using the main channel")
            await self._notify_session_needed(job)
            return None
        try:
            info = await user_session.ensure_anime_channel(self.client, job.title)
        except user_session.UserSessionError as exc:
            log.warning("user session error: %s", exc)
            await self._notify_session_needed(job, str(exc))
            return None
        except Exception as exc:  # noqa: BLE001
            log.warning("separate anime channel failed: %s", exc)
            return None
        if not info or not info.get("chat_id"):
            return None
        return {
            "chat_id": int(info["chat_id"]),
            "title": info.get("title") or job.title,
            "link": channel_link(info),
            "mapped": True,
            "session_upload": True,
        }

    # ------------------------------------------------------------- publish
    def _engine_rows(self, job: Job, enc_states: dict, profiles: list,
                     done: int, total: int) -> list[dict]:
        """Per-quality rows for the encode engine card (profiles order)."""
        rows = []
        for prof in profiles:
            st = enc_states.get(prof.key) or {}
            res = st.get("result")
            if res is not None:
                rows.append({"stage": "done" if res.get("ok") else "failed",
                             "label": prof.label,
                             **({} if res.get("ok") else {"error": res.get("error", "encode failed")}),
                             **({"size": res.get("size")} if res.get("ok") else {})})
                continue
            if not st.get("started"):
                rows.append({"stage": "wait", "label": prof.label})
                continue
            pct = float(st.get("percent") or 0.0)
            t0 = st.get("t0")
            elapsed_q = max(0.001, time.monotonic() - t0) if t0 else 0.0
            eta = None
            if pct > 2.0:
                eta = fmt_eta(elapsed_q / pct * (100.0 - pct))
            speed_kbs = st.get("speed_kbs")
            rows.append({"stage": "Enc", "label": prof.label, "percent": pct,
                         "speed": (f"{speed_kbs:.2f} KB/s" if speed_kbs else "—"),
                         "speedup": st.get("speed"), "eta": eta,
                         "bytes_done": st.get("bytes_done"),
                         "bytes_total": st.get("bytes_total")})
        return rows

    def _encode_engine_html(self, job: Job, enc_states: dict, profiles: list,
                            *, overall: float, tick: int, up_rows: list | None = None,
                            up_active: int = 0, uploaded: list | None = None) -> str:
        """Render the LIVE ENCODE ENGINE card for the current phase."""
        total = len(profiles)
        done = sum(1 for st in enc_states.values() if isinstance(st.get("result"), dict))
        rows = self._engine_rows(job, enc_states, profiles, done, total)
        rows.extend(up_rows or [])
        t0 = (job.extra or {}).get("_t0")
        elapsed = max(0.0, time.monotonic() - t0) if isinstance(t0, (int, float)) else None
        enc_active = sum(1 for st in enc_states.values()
                         if st.get("started") and not isinstance(st.get("result"), dict))
        system = None
        try:
            from autoanime.services import keepalive
            system = keepalive._runtime_resources()
        except Exception:  # noqa: BLE001
            system = None
        return encode_engine_card(
            title=job.title, task_id=str(job.id), elapsed=elapsed or 0.0,
            done=done, total=total, overall=max(0.0, min(100.0, overall)),
            rows=rows, enc_active=enc_active, up_active=up_active,
            system=system, tick=tick,
        )

    def _upload_engine_html(self, job: Job, encoded: list[dict],
                            up_states: dict, up_done: dict, tick: int) -> str:
        """Engine card for the upload phase: Uploaded/Up/waiting rows.

        ``up_states`` holds every good quality still to upload
        (``{"percent": float, "started": bool}``); ``up_done`` maps
        completed profile keys to their stored sizes.
        """
        good = [e for e in encoded if e.get("ok")]
        rows = []
        for e in encoded:
            prof = e["profile"]
            if not e.get("ok"):
                rows.append({"stage": "failed", "label": prof.label,
                             "error": e.get("error", "failed")})
            elif prof.key in up_done:
                rows.append({"stage": "done", "label": prof.label,
                             "size": up_done[prof.key]})
            elif prof.key in up_states:
                st = up_states[prof.key]
                pct = float(st.get("percent") or 0.0)
                size = int(e.get("size") or 0)
                if st.get("started"):
                    rows.append({"stage": "Up", "label": prof.label, "percent": pct,
                                 "bytes_done": int(size * pct / 100.0),
                                 "bytes_total": size})
                else:
                    rows.append({"stage": "wait", "label": prof.label})
            else:
                rows.append({"stage": "wait", "label": prof.label})
        partial = sum(float(up_states[k].get("percent") or 0.0)
                      for k in up_states if up_states[k].get("started")
                      and k not in up_done) / 100.0
        overall = ((len(up_done) + partial) / len(good) * 100.0) if good else 0.0
        up_active = sum(1 for k, st in up_states.items()
                        if st.get("started") and k not in up_done)
        t0 = (job.extra or {}).get("_t0")
        elapsed = max(0.0, time.monotonic() - t0) if isinstance(t0, (int, float)) else 0.0
        system = None
        try:
            from autoanime.services import keepalive
            system = keepalive._runtime_resources()
        except Exception:  # noqa: BLE001
            system = None
        return encode_engine_card(
            title=job.title, task_id=str(job.id), elapsed=elapsed,
            done=len(up_done), total=len(good) or 1,
            overall=max(0.0, min(100.0, overall)),
            rows=rows, enc_active=0, up_active=up_active,
            system=system, tick=tick, done_word="Uploaded",
        )

    async def _encode_qualities(self, job: Job, source_file: str, workdir: Path,
                                duration: float, profiles: list, do_encode: bool,
                                panel: LivePanel) -> list[dict]:
        """Encode every requested quality, up to ENCODE_CONCURRENCY at once.

        Per-quality progress states feed the LIVE ENCODE ENGINE card;
        failures stay isolated per quality (warnings + failed rows).
        Returns the ``encoded`` result list in profile order.
        """
        loop = asyncio.get_running_loop()
        concurrency = max(1, int(getattr(config, "ENCODE_CONCURRENCY", 2) or 1))
        sem = asyncio.Semaphore(concurrency)
        enc_states: dict[str, dict] = {}
        tick = {"n": 0}
        t_all0 = time.monotonic()

        async def run_one(prof, out):
            st = enc_states[prof.key]

            def enc_cb(pct, speed, _q=st["q"]):
                _q.put({"percent": pct, "speed": speed})

            async with sem:
                st["t0"] = time.monotonic()
                st["started"] = True
                future = loop.run_in_executor(
                    None,
                    lambda: encode_video(
                        source_file, out, prof,
                        title=f"{job.title} - Episode {job.episode}",
                        duration=duration, progress_cb=enc_cb, job_id=job.id,
                        subtitles=(job.extra or {}).get("subtitles"),
                    ),
                )
                job.extra.setdefault("futures", []).append(future)
                res = await future
            st["result"] = res
            return res

        tasks = []
        for i, prof in enumerate(profiles, 1):
            out = workdir / f"{sanitize_filename(f'{job.title} S{job.season}E{job.episode} {prof.label}')}.{prof.ext}"
            enc_states[prof.key] = {"percent": 0.0, "speed": "—", "q": queue.Queue(),
                                    "out": out, "started": False, "t0": None,
                                    "last_size": 0, "last_ts": t_all0, "speed_kbs": 0.0}
            tasks.append(asyncio.create_task(run_one(prof, out)))

        try:
            while any(not t.done() for t in tasks):
                for st in enc_states.values():
                    _drain_enc(st["q"], st)
                # bytes/speed from the growing output files (real KB/s)
                for prof, st in ((p, enc_states[p.key]) for p in profiles):
                    if st.get("started") and not isinstance(st.get("result"), dict):
                        try:
                            size = st["out"].stat().st_size
                        except OSError:
                            size = st.get("last_size") or 0
                        dt = max(0.001, time.monotonic() - st["last_ts"])
                        st["speed_kbs"] = max(0.0, (size - st["last_size"]) / dt / 1024.0)
                        st["last_size"], st["last_ts"] = size, time.monotonic()
                        st["bytes_done"] = size
                        st["bytes_total"] = None
                tick["n"] += 1
                overall = sum(float(enc_states[p.key].get("percent") or 0.0)
                              for p in profiles) / max(1, len(profiles))
                await panel.update(self._encode_engine_html(
                    job, enc_states, profiles, overall=overall, tick=tick["n"]), force=True)
                await asyncio.sleep(0.6)
            for st in enc_states.values():
                _drain_enc(st["q"], st)
        finally:
            for t in tasks:
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        encoded: list[dict] = []
        for prof in profiles:
            st = enc_states[prof.key]
            res = st.get("result")
            if res is not None and res.get("ok"):
                encoded.append({"profile": prof, "path": res["path"], "size": res["size"],
                                "ok": True, "meta": res.get("meta", {})})
            else:
                err = (res or {}).get("error", "encode failed") if isinstance(res, dict) else "encode failed"
                encoded.append({"profile": prof, "ok": False, "error": err})
                (job.extra.setdefault("warnings", [])).append(
                    f"{prof.label}: encode failed — {str(err)[:60]}")
        return encoded

    async def _upload_qualities(self, job: Job, ep_key: str, encoded: list[dict],
                                thumb: str | None, store_chat: int,
                                use_session: bool, panel: LivePanel,
                                file_rows: list) -> tuple[list, int, dict]:
        """Upload every good quality, up to UPLOAD_CONCURRENCY at once.

        Durable intent rows are written BEFORE any upload starts; the
        session→bot fallback is per file; failures stay isolated per
        quality (warnings + failed rows).  Returns
        ``(available_indices, uploaded_count, up_done)`` — ``file_rows``
        is filled in profile order for the done card.
        """
        good = [e for e in encoded if e.get("ok")]
        loop = asyncio.get_running_loop()
        concurrency = max(1, int(getattr(config, "UPLOAD_CONCURRENCY", 2) or 1))
        sem = asyncio.Semaphore(concurrency)
        up_states: dict[str, dict] = {}
        up_done: dict[str, int] = {}
        available_indices: list[int] = []
        uploaded_count = 0
        tick = {"n": 0}

        # ---- durable prep (sequential, BEFORE any upload) ------------------
        for e in encoded:
            prof = e["profile"]
            if not e.get("ok"):
                file_rows.append({"label": prof.label, "ok": False,
                                  "error": e.get("error", "failed")})
                continue
            q_idx = quality_index(prof.key)
            if job.extra.get("recovered"):
                prior = None
                try:
                    prior = await db_module.db.get_file(ep_key, str(q_idx))
                except Exception:  # noqa: BLE001
                    prior = None
                if prior and int(prior.get("message_id") or 0) > 0:
                    available_indices.append(q_idx)
                    file_rows.append({"label": prof.label, "key": prof.key, "ok": True,
                                      "size": int(prior.get("size") or 0),
                                      "via": "recovered — already stored"})
                    up_done[prof.key] = int(prior.get("size") or 0)
                    uploaded_count += 1
                    continue
            try:
                await db_module.db.save_file(ep_key, str(q_idx), store_chat, 0, None,
                                             e.get("size") or 0)
            except Exception:  # noqa: BLE001
                pass
            up_states[prof.key] = {"percent": 0.0, "started": False}

        async def upload_one(e):
            prof = e["profile"]
            st = up_states[prof.key]

            def up_cb(pct, _k=prof.key):
                cur = up_states.get(_k)
                if cur is not None:
                    cur["percent"] = pct

            caption_short = (
                f"<b>{escape(job.title)}</b> — S{escape(job.season)} E{escape(job.episode)} "
                f"[{escape(prof.label)}]"
            )
            via = "user-session" if use_session else "bot"
            async with sem:
                st["started"] = True
                try:
                    if use_session:
                        msg = await user_session.upload_as_user(
                            store_chat, e["path"], caption_short, thumb=thumb)
                    else:
                        res = await upload_media(
                            self.client, store_chat, e["path"], caption_short,
                            thumbnail=thumb, progress_cb=up_cb,
                            disable_notification=(store_chat != job.chat_id),
                        )
                        msg = res["messages"][-1]
                except Exception as exc:  # noqa: BLE001
                    if use_session:
                        log.warning("user-session upload failed for %s, falling back to bot: %s",
                                    prof.key, exc)
                        try:
                            res = await upload_media(
                                self.client, store_chat, e["path"], caption_short,
                                thumbnail=thumb,
                                disable_notification=(store_chat != job.chat_id),
                            )
                            msg = res["messages"][-1]
                            via = "session→bot"
                            log.info("upload for %s succeeded via bot fallback", prof.key)
                        except Exception as exc2:  # noqa: BLE001
                            log.warning("upload failed for %s: %s", prof.key, exc2)
                            (job.extra.setdefault("warnings", [])).append(
                                f"{prof.label}: upload failed — {str(exc2)[:60]}")
                            return ("failed", {"label": prof.label, "ok": False,
                                               "error": str(exc2)[:80],
                                               "via": "session→bot"})
                    else:
                        log.warning("upload failed for %s: %s", prof.key, exc)
                        (job.extra.setdefault("warnings", [])).append(
                            f"{prof.label}: upload failed — {str(exc)[:60]}")
                        return ("failed", {"label": prof.label, "ok": False,
                                           "error": str(exc)[:80], "via": via})
            row = await self._register_upload(job, ep_key, prof, e, msg, via, store_chat)
            if not row.get("ok"):
                return ("failed", row)
            up_done[prof.key] = int(e.get("size") or 0)
            return ("ok", row, quality_index(prof.key))

        tasks = {e["profile"].key: asyncio.create_task(upload_one(e))
                 for e in encoded
                 if e.get("ok") and e["profile"].key in up_states}
        outcomes: dict[str, object] = {}
        try:
            while any(not t.done() for t in tasks.values()):
                tick["n"] += 1
                await panel.update(self._upload_engine_html(
                    job, encoded, up_states, up_done, tick["n"]), force=True)
                await asyncio.sleep(1.5)
            values = await asyncio.gather(*tasks.values(), return_exceptions=True)
            outcomes = dict(zip(tasks.keys(), values))
        finally:
            for t in tasks.values():
                if not t.done():
                    t.cancel()
            await asyncio.gather(*tasks.values(), return_exceptions=True)

        for e in encoded:
            prof = e["profile"]
            out = outcomes.get(prof.key)
            if out is None:
                continue
            if isinstance(out, Exception):
                file_rows.append({"label": prof.label, "ok": False,
                                  "error": str(out)[:80]})
                continue
            if out[0] == "ok":
                file_rows.append(out[1])
                uploaded_count += 1
                available_indices.append(out[2])
            else:
                file_rows.append(out[1])
        return available_indices, uploaded_count, up_done

    async def _encode_and_publish(self, job: Job, source_file: str, workdir: Path,
                                  panel: LivePanel) -> None:
        client = self.client
        requested = job.qualities or [p.key for p in active_qualities()]
        order = {p.key: i for i, p in enumerate(active_qualities())}
        seen = set()
        profiles = []
        for k in sorted(requested, key=lambda x: order.get(get_profile(x).key, 99)):
            prof = get_profile(k)
            if prof.key not in seen:
                seen.add(prof.key)
                profiles.append(prof)

        meta = probe_media(source_file)
        duration = meta.get("duration") or 0.0
        loop = asyncio.get_running_loop()
        _check_disk(workdir)

        # ---- 1. encode every requested quality (parallel) -------------------
        encoded: list[dict] = []
        do_encode = await _should_encode(job)
        job.extra["encoded"] = bool(do_encode)
        if not do_encode:
            # No encoding (or ENCODE=False): upload the source file as-is.
            prof0 = get_profile(config.DEFAULT_QUALITY)
            encoded.append({"profile": prof0, "path": source_file,
                            "size": Path(source_file).stat().st_size, "ok": True})
            profiles = [prof0]
        if do_encode:
            encoded = await self._encode_qualities(job, source_file, workdir,
                                                   duration, profiles, True, panel)

        good = [e for e in encoded if e.get("ok")]
        if not good:
            errs = "; ".join(f"{e['profile'].label}: {e.get('error')}" for e in encoded)
            raise RuntimeError(f"All encodes failed — {errs[:300]}")

        # ---- 2. thumbnail ---------------------------------------------------
        thumb = await asyncio.to_thread(
            make_thumbnail, good[0]["path"], workdir / "thumb.jpg",
            title=job.title, season=job.season, episode=job.episode,
            quality=good[0]["profile"].label, duration=duration,
        )

        # ---- 3. upload files to the store channel ---------------------------
        target = await self._resolve_target_channel(job)
        use_session = bool(target and target.get("session_upload") and user_session.configured())
        if target:
            store_chat = int(target["chat_id"])
        else:
            store_chat = config.BACKUP_CHANNEL or config.MAIN_CHANNEL or job.chat_id
        ep_key = make_ep_key(job.title, job.season, job.episode)
        file_rows: list[dict] = []
        available_indices, uploaded_count, _up_done = await self._upload_qualities(
            job, ep_key, encoded, thumb, store_chat, use_session, panel, file_rows)

        # ---- 3b. original (OG_UPLOAD, Auto Anime Bot) ----------------------------
        extra_buttons: list[tuple[str, str]] = []
        if config.OG_UPLOAD:
            try:
                og_path = Path(source_file)
                og_caption = (
                    f"<b>{escape(job.title)}</b> — S{escape(job.season)} E{escape(job.episode)} [Original]"
                )[:1024]
                og_res = await upload_media(
                    client, store_chat, og_path, og_caption, as_document=True,
                    thumbnail=thumb,
                    disable_notification=(store_chat != job.chat_id),
                )
                og_msg = og_res["messages"][-1] if og_res.get("messages") else None
                if og_msg is None or int(getattr(og_msg, "id", 0) or 0) <= 0:
                    raise RuntimeError("OG upload returned no message")
                og_size = og_path.stat().st_size
                await db.save_file(ep_key, "og", store_chat, og_msg.id, file_id_of(og_msg), og_size)
                file_rows.append({"label": "Original", "ok": True, "size": og_size})
                extra_buttons.append(("📁 Original", "og"))
            except Exception as exc:  # noqa: BLE001
                log.warning("OG upload failed: %s", exc)

        if not available_indices:
            raise RuntimeError("Files were encoded but every upload failed")

        # ---- 4. final cards ---------------------------------------------------
        channel_url = config.MAIN_CHANNEL_URL
        support_url = config.SUPPORT_URL
        sample_url = None
        if config.SS_UPLOAD and config.CLOUD_CHANNEL:
            try:
                from autoanime.services.extras import upload_sample_bundle
                bundle = await upload_sample_bundle(
                    client, config.CLOUD_CHANNEL, source_file, workdir, title=job.title,
                )
                sample_url = bundle.get("url")
            except Exception as exc:  # noqa: BLE001
                log.warning("sample bundle failed: %s", exc)
        buttons = episode_card_buttons(ep_key, available_indices, channel_url, support_url,
                                       extra=extra_buttons)
        channel_buttons = episode_card_buttons(
            ep_key, available_indices, channel_url, support_url,
            bot_username=config.BOT_USERNAME, for_channel=True,
            extra=extra_buttons, sample_url=sample_url,
        )
        total_size = sum(e.get("size", 0) for e in good) + sum(
            f.get("size", 0) for f in file_rows if f.get("label") == "Original"
        )

        is_video = job.kind in ("tube", "video")
        pm_html = done_card(
            title=job.title, season=job.season, episode=job.episode,
            files=file_rows, synopsis=job.synopsis, ep_key=ep_key,
            episode_label="Video" if is_video else "Episode",
        )
        await panel.finish(pm_html, reply_markup=buttons)

        quality_line = " · ".join(get_profile(config.QUALITIES[i]).label for i in available_indices if i < len(config.QUALITIES))
        caption = episode_caption(
            title=job.title, season=job.season, episode=job.episode,
            quality=quality_line or "HD", audio=job.audio or "Japanese",
            size=human_size(total_size), synopsis=job.synopsis,
            genres=job.genres, score=job.score, year=job.year,
            style=config.EPISODE_CAPTION_STYLE,
        )
        if target and target.get("mapped"):
            # Mapped / separate channel: episode card with quality deep-link buttons.
            try:
                if thumb and Path(thumb).exists():
                    await client.send_photo(store_chat, thumb, caption=caption,
                                            reply_markup=channel_buttons)
                else:
                    await client.send_message(store_chat, caption, reply_markup=channel_buttons)
            except Exception as exc:  # noqa: BLE001
                log.warning("mapped channel post failed: %s", exc)

        main_markup = channel_buttons
        if target and target.get("mapped") and config.MAPPING_BATCH_MODE:
            # Batch mode: main channel card points at the mapped channel (the reference implementation style).
            dl_btn = btn("📥 Download", url=target["link"], style=SUCCESS, raw=True) if target.get("link") else None
            rows = []
            if dl_btn is not None:
                rows.append([dl_btn])
            rows.append([
                btn("📢 Channel", url=channel_url, style=PRIMARY),
                btn("💬 Support", url=support_url, style=PRIMARY),
            ])
            main_markup = kb(*rows)
        mapped_to_main = bool(target and target.get("mapped") and int(config.MAIN_CHANNEL) == int(store_chat or 0))
        if job.announce and config.MAIN_CHANNEL and int(config.MAIN_CHANNEL) != int(job.chat_id) \
                and not mapped_to_main:
            try:
                if thumb and Path(thumb).exists():
                    await client.send_photo(config.MAIN_CHANNEL, thumb, caption=caption,
                                            reply_markup=main_markup)
                else:
                    await client.send_message(config.MAIN_CHANNEL, caption,
                                              reply_markup=main_markup)
            except Exception as exc:  # noqa: BLE001
                log.warning("main channel post failed: %s", exc)

        try:
            await db.mark_uploaded(ep_key, job.title, job.season, job.episode,
                                   ",".join(_uploaded_quality_keys(file_rows)))
        except Exception as exc:  # noqa: BLE001
            self.stats["persist_errors"] += 1
            log.warning("mark_uploaded failed for %s: %s", ep_key, exc)
            (job.extra.setdefault("warnings", [])).append(
                "completion state not recorded (storage write failed)")
            try:
                from autoanime.services.errorlog import report_error
                await report_error("Completion state not recorded", exc,
                                   context={"Ep key": ep_key, "Job id": job.id,
                                            "Note": "files delivered but uploads table not updated"})
            except Exception:  # noqa: BLE001
                pass
        summary = " · ".join(
            f"{f['label']}: {human_size(f.get('size'))}" for f in file_rows if f.get("ok")
        )
        engine_line = f"engine: {_engine_label(job.extra.get('engine'))}"
        log_html = simple_card(
            "✅ Uploaded",
            f"<p><b>{escape(job.title)}</b> — S{escape(job.season)} E{escape(job.episode)}</p>"
            f"<blockquote>{escape(summary)}<br/>{escape(engine_line)}</blockquote>")
        log_targets = []
        if config.LOG_CHANNEL and int(config.LOG_CHANNEL) not in (int(job.chat_id), int(store_chat or 0)):
            log_targets.append(config.LOG_CHANNEL)
        if config.LOG_ON_MAIN and config.MAIN_CHANNEL and int(config.MAIN_CHANNEL) not in (
            int(job.chat_id), int(store_chat or 0), *[int(t) for t in log_targets]
        ):
            log_targets.append(config.MAIN_CHANNEL)
        for target in log_targets:
            await send_card(client, target, log_html)

        # ---- 5. auto delete in PM ---------------------------------------------
        try:
            delete_secs = int(await db.get_setting("auto_delete", str(config.AUTO_DELETE_SECS)) or 0)
        except (TypeError, ValueError):
            delete_secs = 0
        if delete_secs > 0 and job.chat_id == job.user_id and panel.message_id:
            asyncio.create_task(self._delayed_delete(job.chat_id, panel.message_id, delete_secs))

    async def _run_episode(self, job: Job) -> None:
        workdir = config.DOWNLOAD_DIR / f"job_{job.id}"
        workdir.mkdir(parents=True, exist_ok=True)
        try:
            _check_disk(workdir)
            # fill in synopsis / score from AniList if the caller did not
            if not job.synopsis and job.kind != "tube":
                try:
                    meta = await anilist.search_best_match(job.title)
                    if meta:
                        job.synopsis = job.synopsis or meta.get("synopsis", "")
                        job.genres = job.genres or meta.get("genres") or []
                        job.score = job.score or meta.get("score")
                        job.year = job.year or meta.get("year")
                except Exception:  # noqa: BLE001
                    pass

            panel = LivePanel(
                self.client, job.chat_id,
                self._progress_html(job, "Queued", 0.0, [("📥 Status", "Waiting for a worker…")]),
                reply_markup=self._progress_kb(job),
            )
            await panel.start()

            source_file = None
            last_exc: Exception | None = None
            for attempt in (1, 2):
                try:
                    if job.kind == "torrent":
                        source_file = await self._acquire_torrent(job, workdir, panel)
                        job.extra["engine"] = "aria2_cli (torrent)"
                    elif job.kind == "tube":
                        source_file, eng = await self._acquire_tube(job, workdir, panel)
                        job.extra["engine"] = eng
                    elif job.kind == "video":
                        source_file, eng = await self._acquire_video(job, workdir, panel)
                        job.extra["engine"] = eng
                    else:
                        source_file, acq = await self._acquire_stream(job, workdir, panel)
                        job.extra["engine"] = acq.get("engine") or "unknown"
                    last_exc = None
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    if attempt == 2:
                        break
                    log.warning("download attempt %s failed for %s: %s — retrying once", attempt, job.title, exc)
                    await panel.update(self._progress_html(
                        job, "Retrying download…", 0.0,
                        [("📥 Status", "First attempt failed — trying again")],
                    ), force=True)
            if last_exc is not None or source_file is None:
                raise last_exc or RuntimeError("Download failed")

            await self._encode_and_publish(job, source_file, workdir, panel)
        finally:
            asyncio.create_task(self._safe_cleanup(job, workdir))

    # --------------------------------------------------------------- manga job
    async def _run_manga(self, job: Job) -> None:
        client = self.client
        src_id = job.extra.get("source", "")
        chapter = job.extra.get("chapter") or {}
        series = job.extra.get("series") or {}
        fmt = (job.extra.get("fmt") or "pdf").lower()
        workdir = config.DOWNLOAD_DIR / f"manga_{job.id}"
        workdir.mkdir(parents=True, exist_ok=True)
        title = series.get("title") or job.title or "Manga"
        chapter_title = chapter.get("title") or "Chapter"
        state = {"pct": 0.0}
        panel = LivePanel(
            client, job.chat_id,
            progress_card(
                title=title, episode=chapter_title, stage="Downloading pages",
                percent=0.0, rows=[("📚 Source", manga_service.source_name(src_id))],
            ),
            reply_markup=self._progress_kb(job),
        )
        await panel.start()
        try:
            task = asyncio.create_task(manga_service.build_chapter(
                src_id, chapter, series, workdir, fmt=fmt,
                progress_cb=lambda p, stage=None: state.update(
                    pct=p, stage=stage or state.get("stage", "Downloading pages")),
            ))
            job.extra.setdefault("futures", []).append(task)

            def _stage_rows():
                stage = state.get("stage", "Downloading pages")
                pct = state.get("pct", 0.0)
                return stage, [
                    ("📄 Pages", f"{progress_bar(state['pct'])} {state['pct']:.0f}%"),
                    ("📚 Source", manga_service.source_name(src_id)),
                ]

            while not task.done():
                stage, rows = _stage_rows()
                await panel.update(progress_card(
                    title=title, episode=chapter_title, stage=stage,
                    percent=state.get("pct", 0.0), rows=rows,
                ))
                await asyncio.sleep(1.2)
            res = await task
            if not res.get("ok"):
                raise RuntimeError(res.get("error") or "chapter build failed")
            state.update(pct=0.0, stage="Uploading")

            synopsis = ""
            try:
                meta = await anilist.search_best_match(title)
                if meta and meta.get("synopsis"):
                    synopsis = str(meta["synopsis"])
                elif series.get("description"):
                    synopsis = str(series.get("description"))
            except Exception:  # noqa: BLE001
                synopsis = str(series.get("description") or "")

            caption = (
                f"<b>✦ {escape(title)} ✦</b>\n{DIVIDER}\n"
                f"➥ <b>Chapter</b> : <code>{escape(chapter_title)}</code>\n"
                f"➥ <b>Format</b>  : <code>{fmt.upper()}</code>\n"
                f"➥ <b>Pages</b>   : <code>{res.get('pages')}</code>"
                + (f" <i>({res.get('skipped')} skipped)</i>" if res.get("skipped") else "") + "\n"
                f"➥ <b>Size</b>    : <code>{escape(human_size(res.get('size')))}</code>\n"
                + (f"{DIVIDER}\n<blockquote>“{escape(truncate(synopsis, 360))}”</blockquote>\n" if synopsis else "")
                + f"<b>✦ {escape(config.BRAND_NAME)} ✦</b>"
            )[:1024]
            buttons = kb(
                [btn("📢 Channel", url=config.MAIN_CHANNEL_URL, style=PRIMARY),
                 btn("📚 Search More", "hint:manga", style=SUCCESS)],
                [btn("🏠 Home", "home", style=DANGER)],
            )
            # ---- upload with a live panel (the old version froze the card
            # at 100% pages for the whole upload) --------------------------
            upload_task = asyncio.create_task(upload_media(
                client, job.chat_id, res["path"], caption,
                reply_markup=buttons, as_document=True,
                progress_cb=lambda pct: state.update(pct=pct),
            ))
            while not upload_task.done():
                await panel.update(progress_card(
                    title=title, episode=chapter_title, stage="Uploading",
                    percent=state.get("pct", 0.0),
                    rows=[("📤 Upload", f"{progress_bar(state.get('pct', 0.0))} {state.get('pct', 0.0):.0f}%"),
                          ("📦 File", f"{escape(fmt.upper())} · {human_size(res.get('size'))}"),
                          ("📚 Source", manga_service.source_name(src_id))],
                ))
                await asyncio.sleep(1.2)
            up_res = await upload_task
            up_msgs = (up_res or {}).get("messages") or []
            if not up_msgs or int(getattr(up_msgs[-1], "id", 0) or 0) <= 0:
                raise RuntimeError("chapter upload returned no verifiable message")

            await panel.finish(
                simple_card(
                    "✅ Chapter sent",
                    f"<p><b>{escape(title)}</b> — {escape(chapter_title)}</p>"
                    + f"<blockquote>{escape(fmt.upper())} • {res.get('pages')} pages"
                    + (f" ({res.get('skipped')} skipped)" if res.get("skipped") else "")
                    + f" • {human_size(res.get('size'))}</blockquote>"),
                reply_markup=buttons,
            )
            if config.LOG_CHANNEL and int(config.LOG_CHANNEL) != int(job.chat_id):
                await send_card(client, config.LOG_CHANNEL,
                                f"<b>📚 Manhua</b> — {escape(title)} • {escape(chapter_title)} ({escape(fmt.upper())})")
        finally:
            asyncio.create_task(self._safe_cleanup(job, workdir))


# ---------------------------------------------------------------------------
# file-store callback
# ---------------------------------------------------------------------------
async def send_stored_quality(client, callback, ep_key: str, qidx: int | str):
    """Copy a stored quality file to the user's private chat."""
    rec = await db.get_file(ep_key, str(qidx))
    if not rec:
        return False, "This quality is not available anymore."
    try:
        await copy_stored_file(client, callback.from_user.id, rec)
        return True, "Sent — check your private chat."
    except Exception as exc:  # noqa: BLE001
        log.warning("copy stored file failed: %s", exc)
        return False, "Could not send the file. Start the bot in private chat first."


manager = JobManager()
