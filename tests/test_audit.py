"""Regression tests for problems found by auditing the service."""
import io, re
import pytest
from fastapi.testclient import TestClient
from tests.test_api import client  # noqa: F401  (fixture)
from dqm import limits


def test_alert_email_must_be_one_address(client):  # noqa: F811
    post = lambda email, name="e": client.post("/datasets", json={"name": name + str(hash(email) % 10**6), "alert_email": email})
    for bad in ["a@x.test, b@y.test", "a@x.test;b@y.test", "a@x.test\nBcc: b@y.test", "<a@x.test>", "a@x.test b@y.test", "nobody", "@x.test", "a@@x.test", "x" * 300 + "@y.test"]:
        r = post(bad)
        assert r.status_code == 422, bad
    assert post("Name.Tag+x@sub.example.org").status_code == 201
    assert client.post("/datasets", json={"name": "blank-email", "alert_email": ""}).status_code == 201     # empty means none
    assert client.post("/datasets", json={"name": "spaced-email", "alert_email": "  ok@x.test "}).status_code == 201
    from dqm.mail import send                                                                               # and the mailer itself refuses lists
    for to in ["a@x.test,b@y.test", "a@x.test b@y.test", "a@x.test\r\nBcc: z@y.test", ""]:
        with pytest.raises(ValueError):
            send(to, "s", "b")


def test_names_are_plain_and_short(client):  # noqa: F811
    assert client.post("/datasets", json={"name": "x" * 101}).status_code == 422
    assert client.post("/datasets", json={"name": "two\nlines"}).status_code == 422
    assert client.post("/datasets", json={"name": "   "}).status_code == 422
    assert client.post("/datasets", json={"name": "  padded  "}).json()["id"]


def test_history_is_bounded_and_keeps_the_baseline(client, monkeypatch):  # noqa: F811
    import psycopg, dqm.isolated
    ds = client.post("/datasets", json={"name": "long-history"}).json()["id"]
    with psycopg.connect(client.dsn, autocommit=True) as c:
        for i in range(200):
            c.execute("INSERT INTO runs (dataset_id, profile, issues) VALUES (%s, %s, '[]')", (ds, f'{{"rows": {i + 1}, "dup_rate": 0, "cols": {{}}}}'))
    profiles = client.get(f"/datasets/{ds}/spec").json()["profiles"]
    assert len(profiles) == 60 and profiles[0]["rows"] == 1 and profiles[-1]["rows"] == 200       # baseline + newest 59
    seen = []
    real = dqm.isolated.check
    monkeypatch.setattr(dqm.isolated, "check", lambda df, hist, *a, **k: (seen.append(len(hist)), real(df, hist, *a, **k))[1])
    client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(b"a\n1\n"))})
    assert seen == [60]                                                                           # runs use the same bounded history


def test_runs_are_pruned_but_the_baseline_stays(client, monkeypatch):  # noqa: F811
    import dqm.api
    monkeypatch.setattr(dqm.api, "RUN_RETENTION", 5)
    ds = client.post("/datasets", json={"name": "pruned"}).json()["id"]
    for i in range(9):
        client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(b"a\n" + b"1\n" * (i + 1)))})
    runs = client.get(f"/datasets/{ds}/runs").json()
    assert len(runs) == 6 and runs[0]["rows"] == 9 and runs[-1]["rows"] == 1                       # newest 5 plus the first run (rows=1)


def test_wide_uploads_are_refused(client):  # noqa: F811
    ds = client.post("/datasets", json={"name": "wide"}).json()["id"]
    wide = lambda n: (",".join(f"c{i}" for i in range(n)) + "\n" + ",".join("1" for _ in range(n)) + "\n").encode()
    r = client.post(f"/datasets/{ds}/upload", files={"file": ("w.csv", io.BytesIO(wide(2500)))})
    assert r.status_code == 422 and "more than the limit of 2000" in r.json()["detail"]
    assert client.get(f"/datasets/{ds}/runs").json() == []
    assert client.post(f"/datasets/{ds}/upload", files={"file": ("w.csv", io.BytesIO(wide(2000)))}).status_code == 200


def test_broken_rules_never_crash_a_run(client):  # noqa: F811
    bad = client.post("/datasets", json={"name": "bad-regex", "rules": [{"col": "a", "regex": "(unclosed"}]})
    assert bad.status_code == 422 and "regular expression" in bad.text                              # caught when saved
    ds = client.post("/datasets", json={"name": "mixed-allowed", "rules": [{"col": "a", "allowed": [1, "x"]}, {"col": "a", "min": 0}]}).json()["id"]
    r = client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(b"a\n-1\n"))})   # caught if it only fails at run time
    assert r.status_code == 200
    issues = r.json()["issues"]
    assert any("could not be applied" in i for i in issues) and any("below min" in i for i in issues)  # the other rule still ran


def test_rate_limit_table_does_not_grow_forever():
    import time
    limits.reset()
    old = time.monotonic() - 3600
    for i in range(6000):
        limits._b[f"fail:10.0.{i // 250}.{i % 250}"].append(old)         # many one-off clients, all long idle
    limits.hit("team:1", 100)
    assert len(limits._b) < 10
    limits.reset()


def test_runner_results_are_bounded(client):  # noqa: F811
    ds = client.post("/datasets", json={"name": "runner-bounds"}).json()["id"]
    ok = {"rows": 1, "dup_rate": 0, "cols": {}}
    post = lambda issues: client.post(f"/datasets/{ds}/results", json={"profile": ok, "issues": issues}).status_code
    assert post(["x" * 500]) == 200 and post(["x" * 501]) == 422 and post(["i"] * 501) == 422


def test_api_responses_are_not_cacheable_or_sniffable(client):  # noqa: F811
    r = client.get("/datasets")
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"


def test_runner_profiles_are_validated_strictly(client):  # noqa: F811
    ds = client.post("/datasets", json={"name": "profile-strict"}).json()["id"]
    good = {"rows": 5, "dup_rate": 0.1, "cols": {"x": {"dtype": "Int64", "null_rate": 0.2, "q": [1.0, 2.0]}},
            "source": {"sampled": True, "estimated_rows": 1000}}
    post = lambda p, **kw: client.post(f"/datasets/{ds}/results", json={"profile": p, "issues": []}, **kw)
    bad = [
        {**good, "cols": {"x": {"dtype": "i", "null_rate": "abc"}}},              # would break the SQL cast behind every history page
        {**good, "cols": {"x": {"dtype": "i", "null_rate": 1.5}}},
        {**good, "cols": {"x": {"dtype": "i", "null_rate": -0.1}}},
        {**good, "rows": 3_000_000_000},                                           # bigger than the integer column: would break the home page
        {**good, "rows": -1}, {**good, "dup_rate": 2}, {**good, "dup_rate": "x"},
        {**good, "cols": {"x": {"dtype": "i", "null_rate": 0, "surprise": 1}}},    # unknown keys
        {**good, "surprise": 1},
        {**good, "cols": {"x": {"dtype": "i" * 101, "null_rate": 0}}},
        {**good, "cols": {"x": {"dtype": "i", "null_rate": 0, "q": [0.0] * 51}}},
        {**good, "cols": {f"c{i}": {"dtype": "i", "null_rate": 0} for i in range(2001)}},
        {**good, "cols": {"y" * 201: {"dtype": "i", "null_rate": 0}}},
        {**good, "source": {"sampled": "maybe"}}, {**good, "source": {"sampled": True, "estimated_rows": -5}},
        {"rows": 1, "cols": {}},                                                   # missing dup_rate
    ]
    for p in bad:
        assert post(p).status_code == 422, str(p)[:80]
    nan = client.post(f"/datasets/{ds}/results", content='{"profile": {"rows": 1, "dup_rate": NaN, "cols": {}}, "issues": []}', headers={"content-type": "application/json"})
    assert nan.status_code == 422                                                  # NaN / Infinity never get stored
    assert client.get("/datasets").status_code == 200 and client.get(f"/datasets/{ds}/runs").json() == []   # nothing bad got in
    assert post(good).status_code == 200 and client.get(f"/datasets/{ds}/runs").status_code == 200
    run = client.get(f"/datasets/{ds}/runs").json()[0]
    assert run["rows"] == 5 and run["sampled"] is True and run["estimated_rows"] == 1000 and abs(run["max_null_rate"] - 0.2) < 1e-9


def test_dashboard_traffic_does_not_lock_everyone_out(client, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient
    anon = TestClient(client.app)
    junk = lambda n, **h: [anon.get("/datasets", headers={"Authorization": f"Bearer junk{i}", **h}).status_code for i in range(n)]
    monkeypatch.setenv("DQM_AUTH_FAIL_PER_MIN", "3")
    # direct exposure: the socket address identifies the caller, as before
    limits.reset(); assert junk(4)[-1] == 429 and anon.get("/datasets", headers=client.keys["a"]).status_code == 429
    # behind the dashboard: every request shares one socket address, so a forwarded address must be used instead
    monkeypatch.setenv("DQM_TRUST_FORWARDED", "1")
    limits.reset()
    assert 429 not in junk(8)                                                       # no forwarded address: failures can't be attributed, nothing is locked
    assert client.get("/datasets").status_code == 200                               # a signed-in user is unaffected
    attacker = {"X-Forwarded-For": "203.0.113.9"}
    assert junk(4, **attacker)[-1] == 429                                           # a visitor with an address does get locked out...
    assert anon.get("/datasets", headers={**client.keys["a"], **attacker}).status_code == 429
    assert anon.get("/datasets", headers={**client.keys["a"], "X-Forwarded-For": "198.51.100.7"}).status_code == 200   # ...but only that visitor
    spoof = {"X-Forwarded-For": "198.51.100.7, 203.0.113.9"}                        # a client-supplied left entry changes nothing: the proxy's (last) one counts
    assert anon.get("/datasets", headers={**client.keys["a"], **spoof}).status_code == 429
    limits.reset()


def test_validation_errors_never_echo_what_was_submitted(client):  # noqa: F811
    r = client.post("/datasets", json={"name": "x" * 101, "pg_dsn": 12345})
    assert r.status_code == 422 and "xxxxxxxx" not in r.text and "12345" not in r.text
    assert all(set(e) == {"loc", "msg", "type"} for e in r.json()["detail"])


def test_freshness_check_never_silently_does_nothing():
    import datetime as dt, polars as pl
    from dqm.core import check
    old = dt.datetime(2020, 1, 1)
    stale = lambda s, **k: check(pl.DataFrame({"ts": s}), [], ts_col="ts", max_age_hours=24, **k)[1]
    for name, s in {"datetime": pl.Series([old] * 2, dtype=pl.Datetime), "date": pl.Series([old.date()] * 2, dtype=pl.Date),
                    "datetime text": pl.Series(["2020-01-01 00:00:00"] * 2), "date text": pl.Series(["2020-01-01"] * 2)}.items():
        assert [i for i in stale(s) if i.startswith("stale:")], name                       # all four are really checked
    aware = pl.Series([dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)], dtype=pl.Datetime("us", "UTC"))
    assert any(i.startswith("stale:") for i in stale(aware))
    now = dt.datetime.now(dt.timezone.utc)
    assert stale(pl.Series([now.date()] * 2, dtype=pl.Date)) == [] and stale(pl.Series([now.replace(tzinfo=None)], dtype=pl.Datetime)) == []   # fresh is fine
    for name, s in {"text": pl.Series(["2020-01-01", "hello"]), "epoch": pl.Series([1577836800] * 2), "all null": pl.Series([None, None], dtype=pl.Datetime),
                    "list": pl.Series([[1], [2]]), "struct": pl.Series([{"a": 1}, {"a": 2}])}.items():
        issues = stale(s)
        assert len(issues) == 1 and issues[0].startswith("config: timestamp column 'ts'"), (name, issues)   # said out loud, never a crash or a skip
    assert any("no rows" in i for i in check(pl.DataFrame({"ts": pl.Series([], dtype=pl.Datetime)}), [], ts_col="ts", max_age_hours=24)[1])


def test_timestamp_column_and_stale_hours_come_as_a_pair(client):  # noqa: F811
    assert client.post("/datasets", json={"name": "half-1", "ts_col": "updated_at"}).status_code == 422
    assert client.post("/datasets", json={"name": "half-2", "max_age_hours": 24}).status_code == 422
    assert client.post("/datasets", json={"name": "half-3", "max_age_hours": 0, "ts_col": "t"}).status_code == 201   # zero hours is a real (strict) setting
    assert client.post("/datasets", json={"name": "both", "ts_col": "updated_at", "max_age_hours": 24}).status_code == 201
    assert client.post("/datasets", json={"name": "neither"}).status_code == 201


def test_unparseable_text_timestamps_are_reported_not_raised():
    import polars as pl
    from dqm.core import check
    for vals in (["a", "b", ""], ["", ""], ["not a date", "also not"], ["12:30", "13:45"]):
        issues = check(pl.DataFrame({"ts": pl.Series(vals)}), [], ts_col="ts", max_age_hours=1)[1]
        assert len(issues) == 1 and issues[0].startswith("config: timestamp column"), (vals, issues)


def test_oversized_bodies_are_refused_before_they_are_read(client, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient
    anon = TestClient(client.app)                                                      # not signed in: the body must not even be read
    monkeypatch.setenv("DQM_MAX_JSON_KB", "10")
    big = b'{"name": "' + b"x" * 20_000 + b'"}'
    r = anon.post("/datasets", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413 and r.json() == {"detail": "request body too large"}
    assert client.post("/datasets", content=big, headers={"content-type": "application/json"}).status_code == 413    # signed in too
    chunks = (big[i:i + 1000] for i in range(0, len(big), 1000))                      # no Content-Length at all: counted as it arrives
    assert anon.post("/datasets", content=chunks, headers={"content-type": "application/json"}).status_code == 413
    assert anon.post("/datasets", content=b'{"name": "small"}', headers={"content-type": "application/json"}).status_code == 401   # small bodies reach auth as before
    assert client.post("/datasets", json={"name": "fits-the-limit"}).status_code == 201
    for path in ("/datasets/1/results", "/alerts/confirm", "/alerts/unsubscribe"):    # every JSON route, including the public ones
        assert anon.post(path, content=big, headers={"content-type": "application/json"}).status_code == 413, path
    monkeypatch.setenv("DQM_MAX_UPLOAD_MB", "0.001")                                  # uploads: their own (larger) cap, refused up front too
    assert anon.post("/datasets/1/upload", files={"file": ("x.csv", b"a\n" + b"1\n" * 600_000)}).status_code == 413   # 1.2 MB > limit + 1 MB of multipart allowance
    monkeypatch.setenv("DQM_MAX_UPLOAD_MB", "50")
    ds = client.post("/datasets", json={"name": "upload-still-works"}).json()["id"]
    assert client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(b"a\\n1\\n"))}).status_code == 200
