"""Scheduler: PostgreSQL is the job queue. `dqm-worker` polls for due datasets; safe to run several."""
import logging, time
try:
    from .api import GRACE, db, init_schema, _run, run_pg_source
except ModuleNotFoundError as e:  # a lean install (pip install dqm) has no web stack
    raise SystemExit(f"{e}. This command needs the server extra: pip install 'dqm[server]'") from None
from . import alerts
from .mail import send

log = logging.getLogger("dqm.worker")
# Overdue = newest run of any kind (success or failure) older than expect * GRACE; datasets with no run yet count from creation.
# One email per silence: only if we haven't alerted since the last run.
MISSED = """SELECT d.id, d.name, d.team_id, d.missed_alerted_at, d.config, COALESCE(max(r.at), d.created_at) AS last FROM datasets d
LEFT JOIN runs r ON r.dataset_id = d.id WHERE d.config->>'expect_every_minutes' IS NOT NULL AND d.config->>'alert_email' IS NOT NULL
GROUP BY d.id
HAVING now() - COALESCE(max(r.at), d.created_at) > (d.config->>'expect_every_minutes')::int * %s * interval '1 minute'
   AND (d.missed_alerted_at IS NULL OR d.missed_alerted_at < COALESCE(max(r.at), d.created_at))"""


def check_missed() -> int:
    n = 0
    with db() as c:
        for d in c.execute(MISSED, (GRACE,)).fetchall():
            every = d["config"]["expect_every_minutes"]
            # Claim before sending: with several workers, each sees the same overdue dataset in the same moment. Whoever's UPDATE finds
            # the row unchanged wins and sends; the others find it already stamped and skip. A send that does not happen un-claims it.
            if not c.execute("UPDATE datasets SET missed_alerted_at = now() WHERE id=%s AND missed_alerted_at IS NOT DISTINCT FROM %s RETURNING id",
                             (d["id"], d["missed_alerted_at"])).fetchone():
                continue
            sent = False
            try:
                if alerts.notify(c, d["team_id"], d["config"]["alert_email"], f"[dqm] {d['name']}: no run received",
                                 f"No check has reported for '{d['name']}' since {d['last']:%Y-%m-%d %H:%M %Z}; one is expected every {every} minutes.\n\n"
                                 "If it runs on your side, check the runner (cron, credentials, network). You will not be emailed again until it reports and then goes quiet again.", send):
                    sent = True
                    n += 1
            except Exception:
                log.exception("missed-run email failed for %s", d["name"])
            if not sent:  # held back (unconfirmed address, cap) or failed: try again on a later pass
                c.execute("UPDATE datasets SET missed_alerted_at = %s WHERE id=%s", (d["missed_alerted_at"], d["id"]))
    return n

CLAIM = """UPDATE datasets SET next_run_at = now() + (config->>'interval_minutes')::int * interval '1 minute'
WHERE id IN (SELECT id FROM datasets WHERE next_run_at <= now() FOR UPDATE SKIP LOCKED) RETURNING id, name"""


def tick() -> int:
    """Claim due datasets (advancing next_run_at first, so a broken source can't hot-loop) and run them."""
    with db() as c:
        due = c.execute(CLAIM).fetchall()
    for d in due:
        try:
            _run(d["id"], run_pg_source)
        except Exception:
            log.exception("run failed for %s", d["name"])  # ponytail: source failures are logged, not emailed
    check_missed()
    cleanup()
    return len(due)


_last_cleanup = 0.0


def cleanup():
    """Hourly: drop email-log rows older than the 1-day windows they are used for (kept 30 days for troubleshooting)."""
    global _last_cleanup
    if time.time() - _last_cleanup > 3600:
        _last_cleanup = time.time()
        with db() as c:
            c.execute("DELETE FROM email_log WHERE at < now() - interval '30 days'")


def main():
    logging.basicConfig(level=logging.INFO)
    while True:  # the schema may not exist yet if we start before the API on a fresh database
        try:
            init_schema()
            break
        except Exception:
            log.exception("cannot reach the database yet; retrying in 5 s")
            time.sleep(5)
    while True:
        try:
            tick()
        except Exception:  # database restarting, network blip: keep going instead of exiting
            log.exception("worker pass failed; retrying in 30 s")
        time.sleep(30)
