# DATABASE AUDIT — architecture comparison and decision

Audited at HEAD against the actual code (`autoanime/db.py`, 62 async
methods, callers in 73 import sites across handlers/services).

## Current implementation (verified)

- SQLite at `DB_PATH` (default under `DATA_DIR`), **one connection per
  operation** (`_run` → `sqlite3.connect` → work → close) executed off the
  event loop via `asyncio.to_thread`.
- WAL journal mode; `timeout=30` busy wait; row factory `sqlite3.Row`.
- 14 tables: `users, admins, settings, user_settings, files, uploads,
  tracks, favorites, mapped_channels, mapped_anime, fsub_channels,
  fsub_requests, anime_channels, user_channels, premium_emoji, job_queue`
  — all natural/PK-keyed, no foreign-key constraints (all references are
  Telegram ids / string keys, enforced at the application layer).
- Job queue: `job_queue(id, payload JSON, status, attempts)`; transitions
  `queued → running → (done|failed|cancelled)`; restart recovery via
  `reset_stale_jobs` (running→queued) + requeue of `queued` rows; durable
  cancellation (status `cancelled` persisted before the task stops; purged
  by `recover()`).
- **Hardened in this phase** (was missing): `synchronous=NORMAL` (the
  recommended WAL pairing), explicit `busy_timeout=30000`,
  `foreign_keys=ON`, retry-with-backoff on transient `locked/busy`
  errors, in-process write serialization (`_write_lock` was defined but
  never used), 5 secondary indexes (`job_queue(status, created_at)`,
  `files(chat_id)`, `user_settings(user_id)`, `favorites(user_id)`,
  `mapped_anime(chat_id)`), schema version stamping (`PRAGMA
  user_version`), atomic queue claim (`claim_queued_job` — compare-and-set
  inside the UPDATE), `get_job_status`, online backup API (`backup_to`).

## Requirements (from the actual product)

| Requirement | Reality |
|---|---|
| Deployment | single Render web-service instance, one asyncio process, 2 job workers |
| Write volume | low: job state transitions, user upserts, file rows — tens/minute at peak |
| Read volume | low-moderate: lookups by PK/primary composite keys |
| Concurrency | in-process only; no second instance, no cross-service sharing |
| Data model | strictly relational: 14 tables, PK/UK constraints, JSON only for job payloads |
| Ops budget | 512 MB RAM instance; no managed-DB budget; backups = files |
| Crash safety | WAL + durable queue + recover() already proven by tests |

## Option comparison

### 1. SQLite (hardened) — **SELECTED**

- Meets every requirement above: single-writer is exactly the deployment
  shape (one process), WAL gives concurrent readers with the writer.
- Zero network hops, zero credentials to leak, zero pool management; the
  whole database is one file — trivially backed up (`backup_to`, new).
- New hardening removes the real failure modes observed in audits:
  transient-lock failures (retry), missing indexes (full scans on
  `job_queue` status), unversioned schema, no backup path.
- Risks & mitigations: cross-process writers would contend → mitigated by
  busy_timeout + retry (and the product forbids multi-instance writes:
  tracker/worker state is in-process); a true multi-instance deployment
  would require PostgreSQL (documented below).

### 2. PostgreSQL — justified **only** for multi-instance

- Would add: managed instance cost, credential management (secrets in
  env, redaction obligations), asyncpg/psycopg pooling, a full adapter
  plus a migration that must be verified before switching production
  storage.
- The current workload gains **nothing measurable**: the bottleneck is
  never DB throughput (tens of small writes/minute), and there is no
  second process that needs shared storage. The only real trigger would
  be scaling to multiple bot instances / a separate worker fleet — none
  exists today.
- Path prepared (see `DATABASE_MIGRATION.md`): schema versioning, backup
  verification, and a documented SQLite→PostgreSQL migration procedure
  so the switch, if ever needed, is a deliberate verified operation, not
  an improvisation.

### 3. MongoDB — rejected

- `MONGO_SRV`/`MONGO_NAME` env aliases exist for config parity but there
  is no adapter — the data model is fully relational (composite PKs,
  unique constraints, status transitions). Document-store semantics would
  weaken the exact guarantees this project relies on (unique
  `files(ep_key, quality)`, atomic queue claims, unique favorites).
- No operational requirement justifies a document store; keeping the
  aliases but not building an adapter is the honest state, and that is
  what ships.

## Decision

**Keep hardened SQLite.** The reliability/concurrency improvement the
upgrade aimed at is delivered by the hardening above (retry, real
serialization, indexes, atomic claim, versioning, backup) without adding
a second managed system. PostgreSQL remains the documented growth path
when — and only when — the deployment becomes multi-instance.

## Verification

- `tests/test_db_hardening.py` (12): pragmas, retry-once success and
  raise-after-budget, index existence, version stamping + idempotent
  init, atomic claim, `get_job_status`, backup/restorable-copy,
  snapshot-isolation, 24-writer concurrency, lock-actually-used.
- Full suite: **380 passed** at this commit; Ruff clean.
