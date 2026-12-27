# DATABASE MIGRATION — schema versioning, backup/restore, PostgreSQL path

## Schema versioning (implemented)

- `db.py` stamps `PRAGMA user_version = SCHEMA_VERSION` on every
  `init()`; `SCHEMA_VERSION = 1` today. `Database.schema_version()`
  reads it back.
- **How to add a migration** (the only sanctioned way to change the
  schema):
  1. Append the DDL to `_SCHEMA` (idempotent `CREATE ... IF NOT EXISTS`
     or `ALTER TABLE` guarded by a version check).
  2. Bump `SCHEMA_VERSION`.
  3. For data migrations, add a `_migrate(conn, from_version)` step in
     `init()` that runs only when the stored version is lower.
  4. Add a test asserting the new shape and the version bump.
- `init()` is idempotent (running it twice never bumps the version —
  regression-tested).

## Backup & restore (implemented)

- **Backup**: `await db.backup_to(path)` — SQLite online backup API,
  safe while the bot is running; the snapshot reflects the backup moment
  and is independent of later writes (tested).
- Cron/ops recipe (Render shell or local):
  ```
  python - <<'PY'
  import asyncio, sys; sys.path.insert(0, '.')
  from autoanime.db import db
  asyncio.run(db.backup_to("backups/audit-%Y%m%d.db"))
  PY
  ```
- **Restore**: stop the bot, move the current `DB_PATH` aside (never
  delete the original), copy the verified backup into place, start the
  bot. Verify with `sqlite3 backup.db "PRAGMA integrity_check"` and
  row-count spot checks (`users`, `files`, `job_queue`) before starting.
- **The original database is never deleted automatically** — any purge
  is a manual operator decision.

## SQLite → PostgreSQL migration procedure (future path)

PostgreSQL is **not** selected today (see `DATABASE_AUDIT.md` — the
single-instance workload gains nothing and takes on credential/pooling
costs). When multi-instance becomes real, this is the verified path:

1. **Preconditions**: schema version current; fresh verified backup; the
   target PostgreSQL instance reachable; `DATABASE_URL` set in the
   environment only (never logged — the redaction rule covers it).
2. **Schema translation**: every `_SCHEMA` table maps 1:1 (`INTEGER
   PRIMARY KEY` → `BIGSERIAL`/`BIGINT PK`, `TEXT` → `TEXT`, composite
   PKs/UNIQUEs as-is, the 5 secondary indexes by the same names). JSON
   `job_queue.payload` becomes `JSONB`.
3. **Data copy**: `scripts/migrate_sqlite_to_postgres.py` (to be written
   when the switch is approved) — reads SQLite row-by-row, inserts in
   explicit transactions per table, preserves every id (no re-sequencing
   of Telegram ids), and writes a manifest of per-table row counts.
4. **Verification gate**: row counts per table must match the SQLite
   source exactly; spot-check relationships (every `files.chat_id`
   exists in `mapped_channels`/`anime_channels` when expected, every
   queued/running job row present with its status); run the application
   read-only against PostgreSQL before enabling writes.
5. **Cutover**: stop the bot → final delta backup → re-run the copy →
   re-verify → point `DATABASE_URL` at the new store → start. SQLite
   stays on disk untouched for rollback; restoration = point back to
   `DB_PATH` and restart.
6. **Never automatic**: production storage never switches until the
   verification gate passes in the same run.

## Environment variables (as shipped)

| Variable | Meaning |
|---|---|
| `DB_PATH` | SQLite file location (default under `DATA_DIR`) |
| `DATA_DIR` | data root for the DB and downloads |
| `MONGO_SRV` / `MONGO_NAME` | accepted for upstream config parity only — no MongoDB adapter exists; the store stays SQLite |
