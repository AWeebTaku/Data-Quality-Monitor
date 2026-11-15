import smtplib, pytest
import dqm.mail, dqm.worker


def test_smtp_calls_have_a_timeout(monkeypatch):
    seen = {}
    class Stop(Exception): ...
    def fake(*a, **k):
        seen.update(k); raise Stop()
    monkeypatch.setattr(smtplib, "SMTP", fake)
    with pytest.raises(Stop):
        dqm.mail.send("a@x.test", "s", "b")
    assert seen["timeout"] == 10
    monkeypatch.setenv("DQM_SMTP_TIMEOUT", "3")
    with pytest.raises(Stop):
        dqm.mail.send("a@x.test", "s", "b")
    assert seen["timeout"] == 3


def test_worker_survives_a_failed_pass(monkeypatch):
    calls = []
    def tick():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database restarting")
        raise SystemExit  # second pass proves it kept looping; stop the test here
    monkeypatch.setattr(dqm.worker, "init_schema", lambda: None)   # main() sets the schema up first, retrying until the database answers
    monkeypatch.setattr(dqm.worker, "tick", tick)
    monkeypatch.setattr(dqm.worker.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit):
        dqm.worker.main()
    assert len(calls) == 2


def test_worker_waits_for_the_database_at_startup(monkeypatch):
    """Started before the database (or the API) is ready: keep retrying instead of exiting."""
    attempts = []
    def init():
        attempts.append(1)
        if len(attempts) < 3:
            raise ConnectionRefusedError("database not up yet")
    monkeypatch.setattr(dqm.worker, "init_schema", init)
    monkeypatch.setattr(dqm.worker, "tick", lambda: (_ for _ in ()).throw(SystemExit))   # first pass after startup ends the test
    monkeypatch.setattr(dqm.worker.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit):
        dqm.worker.main()
    assert len(attempts) == 3
