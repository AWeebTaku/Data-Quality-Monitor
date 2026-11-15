import io, re
import pytest
from fastapi.testclient import TestClient
from tests.test_api import client  # noqa: F401  (fixture)
from dqm import alerts, limits


@pytest.fixture
def mail(client, monkeypatch):  # noqa: F811
    import dqm.api, dqm.worker
    sent = []
    fake = lambda to, subj, body: sent.append((to, subj, body))
    monkeypatch.setattr(dqm.api, "send", fake); monkeypatch.setattr(dqm.worker, "send", fake)
    monkeypatch.setenv("DQM_ALERT_VERIFICATION", "on"); monkeypatch.setenv("DQM_PUBLIC_URL", "http://dash.test")
    limits.reset()
    return sent


token = lambda body, kind: re.search(rf"/alerts/{kind}\?t=([\w=\-]+)", body).group(1)
bad_csv = lambda n=1: {"file": ("x.csv", io.BytesIO(b"a\n" + b"-1\n" * n + b"5\n"))}
mk = lambda client, name, email, **kw: client.post("/datasets", json={"name": name, "alert_email": email, "rules": [{"col": "a", "min": 0}], **kw}).json()["id"]


def test_alerts_wait_for_the_owner_then_flow(client, mail):  # noqa: F811
    anon = TestClient(client.app)
    ds = mk(client, "opt-in", "victim@example.test")
    assert [m[0] for m in mail] == ["victim@example.test"] and "Confirm" in mail[0][1] and "opt-in" not in mail[0][1]   # one opt-in email, nothing else
    assert client.get(f"/datasets/{ds}").json()["alert_email_status"] == "pending"
    client.post(f"/datasets/{ds}/upload", files=bad_csv())
    assert len(mail) == 1                                                       # the issue found stays unmailed until confirmed
    good = token(mail[0][2], "confirm"); mid = len(good) // 2
    forged = good[:mid] + ("A" if good[mid] != "A" else "B") + good[mid + 1:]   # one character changed inside the token
    assert anon.post("/alerts/confirm", json={"token": forged}).status_code == 400
    assert anon.post("/alerts/confirm", json={"token": "confirm|1|victim@example.test"}).status_code == 400   # an unsigned claim is worthless
    assert anon.post("/alerts/confirm", json={"token": token(mail[0][2], "confirm")}).json() == {"email": "victim@example.test"}
    assert client.get(f"/datasets/{ds}").json()["alert_email_status"] == "confirmed"
    client.post(f"/datasets/{ds}/upload", files=bad_csv(2))                      # new issue text: now it is mailed
    assert len(mail) == 2 and "below min" in mail[1][2] and "/alerts/unsubscribe?t=" in mail[1][2]
    assert "\n" not in mail[1][1]


def test_unsubscribe_blocks_the_address_for_everyone(client, mail):  # noqa: F811
    anon = TestClient(client.app)
    ds = mk(client, "to-block", "stranger@example.test")
    anon.post("/alerts/confirm", json={"token": token(mail[0][2], "confirm")})
    client.post(f"/datasets/{ds}/upload", files=bad_csv())
    unsub = token(mail[-1][2], "unsubscribe")
    assert anon.post("/alerts/unsubscribe", json={"token": unsub}).json() == {"email": "stranger@example.test"}
    n = len(mail)
    client.post(f"/datasets/{ds}/upload", files=bad_csv(3))
    assert len(mail) == n and client.get(f"/datasets/{ds}").json()["alert_email_status"] == "suppressed"      # own team: silenced
    mk_b = client.post("/datasets", json={"name": "other-team", "alert_email": "STRANGER@example.test"}, headers=client.keys["b"])
    assert mk_b.status_code == 201 and len(mail) == n                           # another team: not even a confirmation, case-insensitive
    assert anon.post("/alerts/confirm", json={"token": token(mail[0][2], "confirm")}).status_code == 400    # the old confirm link no longer works
    assert anon.post("/alerts/unsubscribe", json={"token": "garbage"}).status_code == 400


def test_confirmation_cooldown_and_team_caps(client, mail, monkeypatch):  # noqa: F811
    ds = mk(client, "cool-1", "cool@example.test"); mk(client, "cool-2", "cool@example.test")
    assert len(mail) == 1                                                       # same address again within a day: no second email
    assert client.post(f"/datasets/{ds}/alert-email/confirmation").json() == {"status": "pending", "sent": False}
    monkeypatch.setenv("DQM_CONFIRMS_PER_DAY", str(_recent_confirms(client) + 2))   # room for exactly two more today
    for i in range(4):
        mk(client, f"cap-{i}", f"cap{i}@example.test")
    assert len([m for m in mail if m[0].startswith("cap")]) == 2                # the third and fourth were refused by the cap


def _recent_confirms(client):
    import psycopg
    with psycopg.connect(client.dsn) as c:
        return c.execute("SELECT count(*) FROM email_log WHERE kind='confirm' AND at > now() - interval '1 day' AND team_id=(SELECT id FROM teams WHERE name='a')").fetchone()[0]


def test_daily_alert_cap_holds_alerts(client, mail, monkeypatch):  # noqa: F811
    anon = TestClient(client.app)
    ds = mk(client, "capped", "capped@example.test")
    anon.post("/alerts/confirm", json={"token": token(mail[0][2], "confirm")})
    monkeypatch.setenv("DQM_ALERTS_PER_DAY", str(_recent_alerts(client) + 1))
    client.post(f"/datasets/{ds}/upload", files=bad_csv(1)); n = len(mail)
    client.post(f"/datasets/{ds}/upload", files=bad_csv(2))
    assert len(mail) == n                                                       # over the cap: held, not sent


def _recent_alerts(client):
    import psycopg
    with psycopg.connect(client.dsn) as c:
        return c.execute("SELECT count(*) FROM email_log WHERE kind='alert' AND at > now() - interval '1 day' AND team_id=(SELECT id FROM teams WHERE name='a')").fetchone()[0]


def test_subject_is_one_line(client, mail, monkeypatch):  # noqa: F811
    import psycopg
    monkeypatch.setenv("DQM_ALERT_VERIFICATION", "off")
    with psycopg.connect(client.dsn, autocommit=True) as c:
        from dqm.api import db
        with db() as d:
            tid = d.execute("SELECT id FROM teams WHERE name='a'").fetchone()["id"]
            alerts.notify(d, tid, "ok@example.test", "[dqm] evil\r\nBcc: victim@example.test " + "x" * 400, "body", lambda *a: mail.append(a))
    assert "\n" not in mail[-1][1] and "\r" not in mail[-1][1] and len(mail[-1][1]) <= 150


def test_public_endpoints_are_rate_limited_and_startup_needs_a_public_url(client, mail, monkeypatch):  # noqa: F811
    anon = TestClient(client.app)
    monkeypatch.setenv("DQM_PUBLIC_PER_MIN", "3"); limits.reset()
    assert [anon.post("/alerts/unsubscribe", json={"token": "x"}).status_code for _ in range(4)] == [400, 400, 400, 429]
    limits.reset()
    monkeypatch.delenv("DQM_PUBLIC_URL")                                        # verification on, nowhere to send people to: refuse to start
    with pytest.raises(RuntimeError, match="DQM_PUBLIC_URL"):
        with TestClient(client.app):
            pass


def test_resend_reports_a_dead_mail_server(client, mail, monkeypatch):  # noqa: F811
    import dqm.api
    ds = mk(client, "smtp-down", "down@example.test")
    monkeypatch.setattr(dqm.api, "send", lambda *a: (_ for _ in ()).throw(ConnectionRefusedError()))
    import psycopg
    with psycopg.connect(client.dsn, autocommit=True) as c:                  # forget the earlier confirmation so a new one is attempted
        c.execute("DELETE FROM email_log WHERE email='down@example.test'")
    r = client.post(f"/datasets/{ds}/alert-email/confirmation")
    assert r.status_code == 502 and "could not be sent" in r.json()["detail"]
    assert client.post("/datasets", json={"name": "smtp-down-2", "alert_email": "down2@example.test"}).status_code == 201   # saving never fails because mail does
