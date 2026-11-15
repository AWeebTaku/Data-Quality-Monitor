"""Settings a team can save must be sensible, bounded, and unable to quietly do nothing (or flag everything)."""
import threading, time
import psycopg, pytest
from fastapi.testclient import TestClient
from tests.test_api import client  # noqa: F401  (fixture)
from dqm import limits


def test_numbers_must_be_finite_and_in_range(client):  # noqa: F811
    raw = lambda body: client.post("/datasets", content=body, headers={"content-type": "application/json"}).status_code
    assert raw('{"name": "nan1", "ts_col": "t", "max_age_hours": NaN}') == 422            # NaN used to crash, and would never flag anything
    assert raw('{"name": "inf1", "ts_col": "t", "max_age_hours": Infinity}') == 422
    post = lambda name, **kw: client.post("/datasets", json={"name": name, **kw}).status_code
    assert post("neg1", ts_col="t", max_age_hours=-5) == 422 and post("huge1", ts_col="t", max_age_hours=1e9) == 422
    assert post("ok-age", ts_col="t", max_age_hours=0.5) == 201
    assert post("e1", alert_email="a@x.test", expect_every_minutes=10**7) == 422
    assert post("k1", key=["a"] * 21) == 422 and post("k2", key=[""]) == 422 and post("t1", ts_col="x" * 201, max_age_hours=1) == 422


@pytest.mark.parametrize("rule", [
    {"col": "a", "min": 0, "max_rate": -1}, {"col": "a", "min": 0, "max_rate": 7},        # a tolerance outside 0-100% always or never flags
    {"col": "a", "min": 10, "max": 1},                                                    # flags every row
    {"col": "a", "allowed": []},                                                          # flags every row
    {"col": ""}, {"col": "a"}, {"col": "a", "min": None, "max": None, "allowed": None, "regex": ""},   # no column / checks nothing
    {"col": "a", "regex": "x" * 501}, {"col": "a", "allowed": list(range(1001))},
    {"col": "a", "min": 0, "unknown_option": 1},
])
def test_rules_that_flag_everything_or_check_nothing_are_refused(client, rule):  # noqa: F811
    r = client.post("/datasets", json={"name": f"bad-rule-{abs(hash(str(rule)))}", "rules": [rule]})
    assert r.status_code == 422, rule


def test_sensible_rules_still_work_and_are_bounded_in_number(client):  # noqa: F811
    post = lambda name, rules: client.post("/datasets", json={"name": name, "rules": rules}).status_code
    assert post("fine-1", [{"col": "a", "min": 0, "max": 0}, {"col": "b", "max": 5}, {"col": "c", "allowed": ["x", 1]}, {"col": "d", "regex": "^a", "max_rate": 1},
                           {"col": "e", "min": "2024-01-01", "max": "2024-12-31"}]) == 201
    assert post("too-many", [{"col": f"c{i}", "min": 0} for i in range(101)]) == 422


def test_scheduled_runs_have_a_minimum_interval(client, monkeypatch):  # noqa: F811
    mk = lambda name, minutes: client.post("/datasets", json={"name": name, "pg_dsn": client.dsn, "pg_table": "src", "interval_minutes": minutes})
    r = mk("every-minute", 1)
    assert r.status_code == 422 and "at most every 5 minutes" in r.json()["detail"]
    assert mk("every-5", 5).status_code == 201
    monkeypatch.setenv("DQM_MIN_INTERVAL_MINUTES", "1")                                   # the operator can lower it
    assert mk("every-1-allowed", 1).status_code == 201


def test_dataset_quota_per_team_even_under_concurrency(client, monkeypatch):  # noqa: F811
    have = len(client.get("/datasets").json())
    monkeypatch.setenv("DQM_MAX_DATASETS_PER_TEAM", str(have + 3))
    codes, lock = [], threading.Lock()
    def make(i):
        c = TestClient(client.app); c.headers.update(client.keys["a"])
        r = c.post("/datasets", json={"name": f"race-{i}"})
        with lock: codes.append(r.status_code)
    threads = [threading.Thread(target=make, args=(i,)) for i in range(10)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert sorted(codes) == [201] * 3 + [403] * 7                                         # exactly the room that was left, however the requests interleave
    r = client.post("/datasets", json={"name": "one-too-many"})
    assert r.status_code == 403 and "limit of" in r.json()["detail"]
    assert client.post("/datasets", json={"name": "other-teams-room"}, headers=client.keys["b"]).status_code == 201   # quotas are per team
    first = client.get("/datasets").json()[-1]["id"]
    assert client.delete(f"/datasets/{first}").status_code == 204
    assert client.post("/datasets", json={"name": "after-delete"}).status_code == 201     # deleting frees a slot


def test_two_workers_send_one_missed_run_email(client, monkeypatch):  # noqa: F811
    import dqm.worker
    sent = []
    monkeypatch.setattr(dqm.worker, "send", lambda to, subj, body: (time.sleep(0.4), sent.append(subj)))   # a slow mail server widens the race
    ds = client.post("/datasets", json={"name": "two-workers", "alert_email": "w@x.test", "expect_every_minutes": 10}).json()["id"]
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("UPDATE datasets SET created_at = now() - interval '1 hour' WHERE id=%s", (ds,))
    results = []
    threads = [threading.Thread(target=lambda: results.append(dqm.worker.check_missed())) for _ in range(2)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert len(sent) == 1 and sum(results) == 1                                          # one email, whichever worker got there first
    assert dqm.worker.check_missed() == 0                                                # and it stays quiet afterwards
    # a held-back alert (unconfirmed address) is un-claimed so it is retried once the address is confirmed
    monkeypatch.setenv("DQM_ALERT_VERIFICATION", "on"); monkeypatch.setenv("DQM_PUBLIC_URL", "http://dash.test")
    ds2 = client.post("/datasets", json={"name": "held-back", "alert_email": "unconfirmed@x.test", "expect_every_minutes": 10}).json()["id"]
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("UPDATE datasets SET created_at = now() - interval '1 hour' WHERE id=%s", (ds2,))
    assert dqm.worker.check_missed() == 0
    with psycopg.connect(client.dsn) as c:
        assert c.execute("SELECT missed_alerted_at FROM datasets WHERE id=%s", (ds2,)).fetchone()[0] is None


def test_unknown_fields_are_errors_not_silently_dropped(client):  # noqa: F811
    r = client.post("/datasets", json={"name": "typo-field", "max_age_hour": 24})            # singular: would otherwise vanish
    assert r.status_code == 422 and "max_age_hour" in r.text
    assert client.post("/datasets", json={"name": "typo-rule", "rules": [{"col": "a", "min": 0, "mxa": 5}]}).status_code == 422
