# SECURITY AUDIT — actual behavior at HEAD

## Permission model (verified server-side)

- Commands: banned users blocked (`common.gate` → `db.is_banned`),
  allowlist enforced when `ALLOWED_USERS` is set, force-sub gate for
  content commands. Admin commands check `_require_admin` **inside** the
  handler; owner commands check `is_owner` **inside**. Hiding buttons is
  never the only guard.
- Callbacks: every route passes `gate_callback`; `adm:*` → admin check,
  `own:*` → owner check inside the handlers; `jcancel:{id}` enforces job
  ownership (own job, or admin). Regression-tested with a
  non-privileged user.
- `/cancel <job_id>`: non-admins may only cancel their own jobs (checked
  inside the handler against the persisted job owner).

## Secrets & diagnostics

- No tokens, session strings, API IDs or credentials are logged or placed
  in cards; error reports (`errorlog.report_error`) send exception type +
  message + short context only (job title/chat id/user id), never raw env
  values.
- Logs: workdirs and job ids only; no user content dumps.

## Deferred by owner direction (Phase 4 skipped)

These two findings from `MASTER_AUDIT.md` were explicitly deferred and
must not be re-introduced without direction:

1. **SSRF / URL validation** — `_fetchable_url()` (arena_sites) still
   validates scheme + netloc only; redirect destinations are not
   re-validated. The bot is a consumer of its own configured catalogue
   sites, but a defence-in-depth pass (private/loopback/link-local
   rejection, DNS-resolve validation, redirect re-check) was specified as
   audit item A2 and skipped.
2. **Diagnostics endpoints** — `/health`, `/ready`, `/selftest` on the
   keepalive server remain unauthenticated (audit item A5); `/live`
   is intentionally public/minimal.

## Error reporting loop safety (Phase 2 era, verified)

- `report_error` dedupes (120 s per signature), rate-caps (20/min),
  guards re-entrancy (`_reporting`), never reports into the owner's own
  chat, and never raises into the original operation. Persistence and
  cleanup failures route through it without recursion.

## Idempotency & data integrity

- Per-quality durable intent rows + verified upload responses prevent
  duplicate publishing after a crash (Phase 2).
- Completion state (`mark_uploaded`) lists only verified qualities.

## Test coverage (security-relevant)

- `tests/test_command_audit.py` — server-side admin/owner enforcement,
  job-cancel ownership, unknown-job handling.
- `tests/test_job_processes.py` — cross-job process isolation.
- `tests/test_upload_verification.py` — unverified responses and storage
  failures can't mark a quality available.
- `tests/test_queue_persistence.py` — persistence failures can't be
  presented as durable.
