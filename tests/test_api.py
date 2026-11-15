import io, os, shutil, tempfile
import numpy as np, psycopg, pgserver, pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    data_dir = tempfile.mkdtemp()
    srv = pgserver.get_server(data_dir)
    os.environ["DQM_DB_DSN"] = dsn = srv.get_uri()
    os.environ["DQM_SECRET_KEY"] = Fernet.generate_key().decode()
    os.environ["DQM_ISOLATE_UPLOADS"] = "0"  # uploads are analyzed in a child process in production; that costs ~0.5 s each, so tests opt out (test_isolation.py opts in)
    os.environ["DQM_ALERT_VERIFICATION"] = "off"; os.environ["DQM_PUBLIC_URL"] = "http://dash.test"  # test_alert_policy.py turns verification on
    os.environ["DQM_ALLOW_PRIVATE_SOURCES"] = "1"  # the test database is a local socket; test_ssrf.py turns this off
    os.environ["DQM_RATE_PER_MIN"] = os.environ["DQM_HEAVY_PER_MIN"] = os.environ["DQM_AUTH_FAIL_PER_MIN"] = "100000"  # tests below set tight ones
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("CREATE TABLE src (id int, amt float, note text)")
        c.execute("INSERT INTO src SELECT i, 100 + (i % 10), CASE WHEN i % 20 = 0 THEN NULL ELSE 'x' END FROM generate_series(1,500) i")
    from dqm.api import app, key_hash
    with TestClient(app) as c:
        c.dsn = dsn
        with psycopg.connect(dsn, autocommit=True) as pg:
            for n in ("a", "b"):
                pg.execute("INSERT INTO teams (name, key_hash) VALUES (%s, %s)", (n, key_hash("key-" + n)))
        c.keys = {n: {"Authorization": f"Bearer key-{n}"} for n in "ab"}
        c.headers.update(c.keys["a"])  # tests act as team a unless they say otherwise
        yield c
    srv.cleanup()
    shutil.rmtree(data_dir, ignore_errors=True)  # cleanup() only stops the server; the ~160 MB data folder stays otherwise


def test_pg_run_history_and_read_only(client):
    ds = client.post("/datasets", json={"name": "src", "pg_dsn": client.dsn, "pg_table": "src", "key": ["id"]}).json()["id"]
    assert client.post(f"/datasets/{ds}/run").json()["issues"] == []
    with psycopg.connect(client.dsn, autocommit=True) as c:  # break the table: type change + nulls
        c.execute("UPDATE src SET note = NULL")
        c.execute("ALTER TABLE src ALTER amt TYPE text USING amt::text")
    issues = client.post(f"/datasets/{ds}/run").json()["issues"]
    assert any(i.startswith("missing") for i in issues) and any(i.startswith("schema") for i in issues)
    assert len(client.get(f"/datasets/{ds}/runs").json()) == 2
    assert "pg_dsn" not in client.get("/datasets").text


def test_connector_cannot_write(client):
    from dqm.pg import fetch
    import psycopg
    with pytest.raises(psycopg.errors.UndefinedTable):
        fetch(client.dsn, 'src"; DROP TABLE src; --')  # quoted as one identifier -> just a missing table
    assert fetch(client.dsn, "src").height > 0
    # direct proof the session is read-only:
    with psycopg.connect(client.dsn, options="-c default_transaction_read_only=on") as c, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        c.execute("CREATE TABLE t (a int)")


def test_upload(client):
    ds = client.post("/datasets", json={"name": "up"}).json()["id"]
    csv = b"a,b\n1,2\n3,4\n"
    r = client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(csv))})
    assert r.json() == {"rows": 2, "issues": []}


def test_scheduler_and_alert_dedupe(client, monkeypatch):
    import dqm.api, dqm.worker
    sent = []
    monkeypatch.setattr(dqm.api, "send", lambda to, subj, body: sent.append((to, body)))
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("CREATE TABLE sched (id int, v text)")
        c.execute("INSERT INTO sched SELECT i, 'x' FROM generate_series(1,200) i")
    ds = client.post("/datasets", json={"name": "sched", "pg_dsn": client.dsn, "pg_table": "sched",
                                         "interval_minutes": 60, "alert_email": "a@b.c"}).json()["id"]
    assert dqm.worker.tick() >= 1                       # due immediately
    assert dqm.worker.tick() == 0                       # next run an hour away
    assert sent == []                                   # clean data, no mail
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("UPDATE sched SET v = NULL")
        c.execute("UPDATE datasets SET next_run_at = now() WHERE id = %s", (ds,))
    dqm.worker.tick()
    assert len(sent) == 1 and "missing" in sent[0][1]
    for _ in range(2):                                  # same problem again: no repeat email
        with psycopg.connect(client.dsn, autocommit=True) as c:
            c.execute("UPDATE datasets SET next_run_at = now() WHERE id = %s", (ds,))
        dqm.worker.tick()
    assert len(sent) == 1
    assert client.post("/datasets", json={"name": "bad", "interval_minutes": 5}).status_code == 422


def test_rules_via_api(client):
    ds = client.post("/datasets", json={"name": "r", "rules": [{"col": "a", "min": 0}]}).json()["id"]
    r = client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(b"a\n1\n-2\n3\n"))}).json()
    assert len(r["issues"]) == 1 and "below min 0" in r["issues"][0]


def test_auth_and_team_isolation(client):
    ds = client.post("/datasets", json={"name": "secret"}).json()["id"]
    csv = {"file": ("x.csv", io.BytesIO(b"a\n1\n"))}
    anon = TestClient(client.app)
    for h in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Basic key-a"}):
        assert anon.get("/datasets", headers=h).status_code == 401
        assert anon.post("/datasets", json={"name": "z"}, headers=h).status_code == 401
        assert anon.get(f"/datasets/{ds}/runs", headers=h).status_code == 401
        assert anon.post(f"/datasets/{ds}/run", headers=h).status_code == 401
        assert anon.post(f"/datasets/{ds}/upload", files=csv, headers=h).status_code == 401
    b = client.keys["b"]
    assert "secret" not in client.get("/datasets", headers=b).text           # list is scoped
    assert client.get(f"/datasets/{ds}/runs", headers=b).status_code == 404  # can't read
    assert client.post(f"/datasets/{ds}/run", headers=b).status_code == 404  # can't run
    assert client.post(f"/datasets/{ds}/upload", files=csv, headers=b).status_code == 404
    assert client.post("/datasets", json={"name": "secret"}, headers=b).status_code == 201  # same name is fine across teams
    assert client.post(f"/datasets/{ds}/upload", files=csv).status_code == 200  # owner still can


def test_dsn_encrypted_at_rest(client, monkeypatch):
    import dqm.api
    from dqm import crypt
    k1 = os.environ["DQM_SECRET_KEY"]
    ds = client.post("/datasets", json={"name": "enc", "pg_dsn": client.dsn, "pg_table": "src"}).json()["id"]
    with psycopg.connect(client.dsn, autocommit=True) as c:
        raw = c.execute("SELECT config::text FROM datasets WHERE id=%s", (ds,)).fetchone()[0]
        assert client.dsn not in raw and "enc:" in raw
        assert client.post(f"/datasets/{ds}/run").status_code == 200       # decrypts and connects
        # legacy plaintext row: still runs, and startup migration encrypts it
        c.execute("""UPDATE datasets SET config = jsonb_set(config, '{pg_dsn}', to_jsonb(%s::text)) WHERE id=%s""", (client.dsn, ds))
    assert client.post(f"/datasets/{ds}/run").status_code == 200
    with dqm.api.db() as c:
        dqm.api.encrypt_legacy(c)
        assert "enc:" in c.execute("SELECT config->>'pg_dsn' AS d FROM datasets WHERE id=%s", (ds,)).fetchone()["d"][:4]
    monkeypatch.setenv("DQM_SECRET_KEY", Fernet.generate_key().decode())    # wrong key
    r = client.post(f"/datasets/{ds}/run")
    assert r.status_code == 500 and "DQM_SECRET_KEY" in r.text and client.dsn not in r.text
    k2 = Fernet.generate_key().decode()
    monkeypatch.setenv("DQM_SECRET_KEY", f"{k2},{k1}")                       # rotation: new key first, old still decrypts
    assert client.post(f"/datasets/{ds}/run").status_code == 200
    assert crypt.encrypt("x") != crypt.encrypt("x")                          # fresh nonce each time
    monkeypatch.setenv("DQM_SECRET_KEY", k2)
    assert crypt.decrypt(crypt.encrypt("x")) == "x"                          # new key alone round-trips


def test_source_failure_alerts(client, monkeypatch):
    import dqm.api, dqm.worker
    sent = []
    monkeypatch.setattr(dqm.api, "send", lambda to, subj, body: sent.append((subj, body)))
    ds = client.post("/datasets", json={"name": "flaky", "pg_dsn": client.dsn, "pg_table": "late_table", "alert_email": "a@b.c"}).json()["id"]
    for _ in range(3):                                        # same failure repeatedly: one email
        assert client.post(f"/datasets/{ds}/run").status_code == 502
    assert len(sent) == 1 and "flaky" in sent[0][0] and "UndefinedTable" in sent[0][1]
    hist = client.get(f"/datasets/{ds}/runs").json()                # every failure is in the history
    assert [h["error"] for h in hist] == ["source error: UndefinedTable"] * 3 and all(h["rows"] is None for h in hist)
    assert client.get(f"/datasets/{ds}/spec").json()["profiles"] == []   # ...but is not a baseline
    assert [d for d in client.get("/datasets").json() if d["id"] == ds][0]["error"]
    assert client.dsn not in sent[0][0] + sent[0][1]          # never leaks the connection string
    with psycopg.connect(client.dsn, autocommit=True) as c:   # source recovers -> re-armed
        c.execute("CREATE TABLE late_table (a int)"); c.execute("INSERT INTO late_table VALUES (1),(2)")
    assert client.post(f"/datasets/{ds}/run").status_code == 200 and len(sent) == 1
    assert len(client.get(f"/datasets/{ds}/spec").json()["profiles"]) == 1
    assert [d for d in client.get("/datasets").json() if d["id"] == ds][0]["error"] is None
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("DROP TABLE late_table")
        c.execute("UPDATE datasets SET next_run_at = now(), config = jsonb_set(config, '{interval_minutes}', '60') WHERE id=%s", (ds,))
    dqm.worker.tick()                                         # the scheduler path alerts too
    assert len(sent) == 2
    assert dqm.worker.tick() == 0                             # and doesn't hot-loop
    # uploads and datasets without an email stay quiet
    up = client.post("/datasets", json={"name": "upl", "alert_email": "a@b.c"}).json()["id"]
    client.post(f"/datasets/{up}/upload", files={"file": ("x.csv", io.BytesIO(b"a\n1\n"))}, headers=client.keys["a"])
    assert len(sent) == 2


def test_missed_run_alert(client, monkeypatch):
    import dqm.worker
    sent = []
    monkeypatch.setattr(dqm.worker, "send", lambda to, subj, body: sent.append((to, subj)))
    age = lambda sql, *a: psycopg.connect(client.dsn, autocommit=True).execute(sql, a)
    assert client.post("/datasets", json={"name": "x", "expect_every_minutes": 10}).status_code == 422  # needs an email
    ds = client.post("/datasets", json={"name": "cron-job", "alert_email": "a@b.c", "expect_every_minutes": 10}).json()["id"]
    assert dqm.worker.check_missed() == 0                                   # just created, not overdue
    age("UPDATE datasets SET created_at = now() - interval '12 minutes' WHERE id=%s", ds)
    assert dqm.worker.check_missed() == 0                                   # 12 min < 10 * 1.5 grace
    age("UPDATE datasets SET created_at = now() - interval '20 minutes' WHERE id=%s", ds)
    flag = lambda i: [d for d in client.get("/datasets").json() if d["id"] == i][0]
    assert flag(ds)["overdue"] is True and flag(ds)["expect_every_minutes"] == 10          # visible on the dashboard too
    assert dqm.worker.check_missed() == 1 and sent[-1][1] == "[dqm] cron-job: no run received"   # never reported
    assert dqm.worker.check_missed() == 0                                   # one email per silence
    good = {"profile": {"rows": 1, "dup_rate": 0, "cols": {}}, "issues": []}
    assert client.post(f"/datasets/{ds}/results", json=good).status_code == 200   # runner reports in
    assert dqm.worker.check_missed() == 0 and flag(ds)["overdue"] is False
    plain = client.post("/datasets", json={"name": "no-expectation"}).json()["id"]
    assert flag(plain)["overdue"] is False and flag(plain)["expect_every_minutes"] is None
    age("UPDATE runs SET at = now() - interval '20 minutes' WHERE dataset_id=%s", ds)       # (time-travel: run came after the 1st alert)
    age("UPDATE datasets SET missed_alerted_at = now() - interval '40 minutes' WHERE id=%s", ds)
    assert dqm.worker.check_missed() == 1 and len(sent) == 2                # went quiet again -> alerts again
    # a failed hosted run also counts as "reported" (it has its own alert), so it doesn't trigger this one
    ds2 = client.post("/datasets", json={"name": "fails", "pg_dsn": client.dsn, "pg_table": "nope", "alert_email": "a@b.c", "expect_every_minutes": 10}).json()["id"]
    age("UPDATE datasets SET created_at = now() - interval '1 day' WHERE id=%s", ds2)
    client.post(f"/datasets/{ds2}/run")
    assert dqm.worker.check_missed() == 0


def test_edit_delete_reset(client):
    from fastapi.testclient import TestClient
    mk = lambda **kw: client.post("/datasets", json={"name": "ed", **kw}).json()["id"]
    ds = mk(pg_dsn=client.dsn, pg_table="src", interval_minutes=60, rules=[{"col": "amt", "min": 0}])
    got = client.get(f"/datasets/{ds}").json()
    assert got["has_dsn"] is True and "pg_dsn" not in got and got["rules"][0]["col"] == "amt"
    # edit without sending the DSN: stored one is kept and still works; rename; schedule off
    assert client.put(f"/datasets/{ds}", json={"name": "ed2", "pg_table": "src", "key": ["id"]}).status_code == 200
    assert client.post(f"/datasets/{ds}/run").status_code == 200
    assert client.get(f"/datasets/{ds}").json()["key"] == ["id"]
    with psycopg.connect(client.dsn) as c:
        assert c.execute("SELECT next_run_at FROM datasets WHERE id=%s", (ds,)).fetchone()[0] is None
    # validation + conflicts
    other = client.post("/datasets", json={"name": "taken"}).json()["id"]
    assert client.put(f"/datasets/{ds}", json={"name": "taken", "pg_table": "src"}).status_code == 409
    assert client.put(f"/datasets/{other}", json={"name": "taken", "pg_table": "x"}).status_code == 422   # table without a stored DSN
    # switching to upload drops the stored credentials
    assert client.put(f"/datasets/{ds}", json={"name": "ed2"}).status_code == 200
    assert client.get(f"/datasets/{ds}").json()["has_dsn"] is False
    # reset history
    for _ in range(2):
        client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(b"a\n1\n"))})
    assert len(client.get(f"/datasets/{ds}/runs").json()) == 3  # incl. the earlier run
    assert client.delete(f"/datasets/{ds}/runs", headers=client.keys["b"]).status_code == 404
    assert client.delete(f"/datasets/{ds}/runs").status_code == 204
    assert client.get(f"/datasets/{ds}/runs").json() == [] and client.get(f"/datasets/{ds}/spec").json()["profiles"] == []
    # other teams / anonymous can't touch it; owner can delete, runs go with it
    b, anon = client.keys["b"], TestClient(client.app)
    assert client.get(f"/datasets/{ds}", headers=b).status_code == 404
    assert client.put(f"/datasets/{ds}", json={"name": "z"}, headers=b).status_code == 404
    assert client.delete(f"/datasets/{ds}", headers=b).status_code == 404
    assert anon.delete(f"/datasets/{ds}").status_code == 401 and anon.put(f"/datasets/{ds}", json={"name": "z"}).status_code == 401
    assert client.delete(f"/datasets/{ds}").status_code == 204 and client.get(f"/datasets/{ds}").status_code == 404
    with psycopg.connect(client.dsn) as c:
        assert c.execute("SELECT count(*) FROM runs WHERE dataset_id=%s", (ds,)).fetchone()[0] == 0


def test_rate_limits(client, monkeypatch):
    from dqm import limits
    from fastapi.testclient import TestClient
    anon = TestClient(client.app)
    limits.reset()
    monkeypatch.setenv("DQM_AUTH_FAIL_PER_MIN", "3")                       # brute force: 3 wrong keys, then locked out
    bad = {"Authorization": "Bearer nope"}
    assert [anon.get("/datasets", headers=bad).status_code for _ in range(4)] == [401, 401, 401, 429]
    assert anon.get("/datasets", headers=client.keys["a"]).status_code == 429   # even a valid key, until the window passes
    assert "retry-after" in anon.get("/datasets").headers
    limits.reset(); monkeypatch.setenv("DQM_AUTH_FAIL_PER_MIN", "100000")
    monkeypatch.setenv("DQM_RATE_PER_MIN", "5")                              # per team, not global
    assert [client.get("/datasets").status_code for _ in range(6)] == [200] * 5 + [429]
    assert client.get("/datasets", headers=client.keys["b"]).status_code == 200
    limits.reset(); monkeypatch.setenv("DQM_RATE_PER_MIN", "100000")
    monkeypatch.setenv("DQM_HEAVY_PER_MIN", "2")                             # run/upload are tighter than reads
    ds = client.post("/datasets", json={"name": "heavy"}).json()["id"]
    up = lambda: client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(b"a\n1\n"))}).status_code
    assert [up(), up(), up()] == [200, 200, 429] and client.get("/datasets").status_code == 200
    limits.reset()


def test_upload_limits(client, monkeypatch):
    from dqm import limits
    import polars as pl
    limits.reset()
    ds = client.post("/datasets", json={"name": "bigfiles"}).json()["id"]
    post = lambda name, data: client.post(f"/datasets/{ds}/upload", files={"file": (name, io.BytesIO(data))})
    monkeypatch.setenv("DQM_MAX_UPLOAD_MB", "0.001")                         # 1 kB
    assert post("x.csv", b"a\n" + b"1\n" * 5000).status_code == 413
    assert post("x.csv", b"a\n1\n").status_code == 200
    monkeypatch.setenv("DQM_MAX_UPLOAD_MB", "50")
    assert post("x.csv", b"\xff\xfe\x00garbage,\"\n\"").status_code == 422             # binary junk: clean error, not a 500
    assert post("x.parquet", b"not parquet").status_code == 422
    buf = io.BytesIO(); pl.DataFrame({"a": range(50)}).write_parquet(buf)
    monkeypatch.setenv("DQM_MAX_ROWS", "10")                                 # small file, too many rows
    assert post("x.parquet", buf.getvalue()).status_code == 413
    monkeypatch.setenv("DQM_MAX_ROWS", "1000")
    assert post("x.parquet", buf.getvalue()).status_code == 200
    assert client.get(f"/datasets/{ds}/runs").json()[0]["rows"] == 50 and len(client.get(f"/datasets/{ds}/runs").json()) == 2  # rejected files leave no run
    limits.reset()


def test_key_management(client):
    from dqm import admin
    from fastapi.testclient import TestClient
    key = admin.create_team("keys-team")
    api = TestClient(client.app)
    h = lambda k: {"Authorization": f"Bearer {k}"}
    ds = api.post("/datasets", json={"name": "d"}, headers=h(key)).json()["id"]
    assert ("keys-team", 1) in admin.list_teams()
    new = admin.rotate_key("keys-team")
    assert new and new != key
    assert api.get("/datasets", headers=h(key)).status_code == 401           # old key revoked at once
    assert api.get("/datasets", headers=h(new)).status_code == 200           # new key works, data intact
    assert [d["name"] for d in api.get("/datasets", headers=h(new)).json()] == ["d"]
    assert admin.rotate_key("no-such-team") is None
    assert admin.delete_team("keys-team") is True and admin.delete_team("keys-team") is False
    assert api.get("/datasets", headers=h(new)).status_code == 401
    with psycopg.connect(client.dsn) as c:                                    # datasets and runs went with the team
        assert c.execute("SELECT count(*) FROM datasets WHERE id=%s", (ds,)).fetchone()[0] == 0
