"""Alert email policy. A team can type any address, so the service must not become a way to mail strangers:
  - opt-in: an address receives nothing until its owner clicks the link in a confirmation email (per team);
  - opt-out: every email carries a link that blocks the address service-wide, for every team, for good;
  - caps: per team per day for alerts and for confirmation requests, and one confirmation per address per day;
  - subjects are single-line and length-limited (team-chosen names go into them).
Self-hosted single-team installs can switch verification off with DQM_ALERT_VERIFICATION=off (suppression and caps still apply)."""
import logging, os
from . import crypt, limits

log = logging.getLogger("dqm.alerts")


def norm(email: str) -> str:
    return email.strip().lower()


def public_url() -> str:
    return os.environ.get("DQM_PUBLIC_URL", "").rstrip("/")  # where the dashboard lives; email links point here


def verification_on() -> bool:
    return os.environ.get("DQM_ALERT_VERIFICATION", "on") != "off"


def status(c, team_id: int, email: str) -> str:
    """'confirmed' (may send), 'pending' (waiting for the owner), or 'suppressed' (owner opted out of everything)."""
    email = norm(email)
    if c.execute("SELECT 1 FROM email_suppressed WHERE email=%s", (email,)).fetchone():
        return "suppressed"
    if not verification_on():
        return "confirmed"
    row = c.execute("SELECT 1 FROM email_recipients WHERE team_id=%s AND email=%s AND confirmed_at IS NOT NULL", (team_id, email)).fetchone()
    return "confirmed" if row else "pending"


def _recent(c, team_id: int, kind: str) -> int:
    return c.execute("SELECT count(*) AS n FROM email_log WHERE team_id=%s AND kind=%s AND at > now() - interval '1 day'", (team_id, kind)).fetchone()["n"]


def _footer(email: str) -> str:
    return f"\n\n--\nDo not want emails like this? Stop all alerts to this address: {public_url()}/alerts/unsubscribe?t={crypt.sign('unsub|' + email)}" if public_url() else ""


def notify(c, team_id: int, to: str, subject: str, body: str, sender) -> bool:
    """Send an alert if policy allows. True if it was sent."""
    to = norm(to)
    if status(c, team_id, to) != "confirmed":
        return False
    if _recent(c, team_id, "alert") >= limits.env("DQM_ALERTS_PER_DAY", 200):
        log.warning("team %s hit its daily alert email cap; holding alerts", team_id)
        return False
    sender(to, " ".join(subject.split())[:150], body + _footer(to))
    c.execute("INSERT INTO email_log (team_id, email, kind) VALUES (%s, %s, 'alert')", (team_id, to))
    return True


def request_confirmation(c, team_id: int, email: str, sender) -> tuple[str, bool]:
    """Ask the address's owner to opt in. Returns (status, sent). Does nothing if already confirmed or suppressed."""
    email = norm(email)
    st = status(c, team_id, email)
    if st != "pending":
        return st, False
    if c.execute("SELECT 1 FROM email_log WHERE email=%s AND kind='confirm' AND at > now() - interval '1 day'", (email,)).fetchone() \
            or _recent(c, team_id, "confirm") >= limits.env("DQM_CONFIRMS_PER_DAY", 10):
        return st, False
    team = c.execute("SELECT name FROM teams WHERE id=%s", (team_id,)).fetchone()["name"]
    sender(email, "Confirm data quality alerts",
           f"The team '{team}' asked to send data quality alerts about its datasets to this address.\n\n"
           f"If that is expected, confirm here (link valid for 7 days):\n{public_url()}/alerts/confirm?t={crypt.sign(f'confirm|{team_id}|{email}')}\n\n"
           "If you did not expect this, do nothing: no alerts will be sent." + _footer(email))
    c.execute("INSERT INTO email_log (team_id, email, kind) VALUES (%s, %s, 'confirm')", (team_id, email))
    return st, True


def confirm(c, token: str) -> str | None:
    """Owner clicked confirm. Returns the address, or None if the link is invalid, expired, or the address opted out."""
    parts = (crypt.unsign(token, ttl=7 * 86400) or "").split("|", 2)
    if len(parts) != 3 or parts[0] != "confirm" or not parts[1].isdigit():
        return None
    team_id, email = int(parts[1]), parts[2]
    if status(c, team_id, email) == "suppressed":
        return None
    c.execute("""INSERT INTO email_recipients (team_id, email, confirmed_at) VALUES (%s, %s, now())
                 ON CONFLICT (team_id, email) DO UPDATE SET confirmed_at = now()""", (team_id, email))
    return email


def unsubscribe(c, token: str) -> str | None:
    parts = (crypt.unsign(token) or "").split("|", 1)
    if len(parts) != 2 or parts[0] != "unsub":
        return None
    c.execute("INSERT INTO email_suppressed (email) VALUES (%s) ON CONFLICT DO NOTHING", (parts[1],))
    c.execute("DELETE FROM email_recipients WHERE email=%s", (parts[1],))
    return parts[1]
