import polars as pl, psycopg
from tests.test_api import client  # noqa: F401  (fixture)
from dqm.core import check
from dqm.pg import fetch_with_info


def make(dsn):
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("CREATE TABLE IF NOT EXISTS big (id int, note text)")
        if c.execute("SELECT count(*) FROM big").fetchone()[0] == 0:
            c.execute("INSERT INTO big SELECT i, 'row number ' || i FROM generate_series(1, 30000) i")
        c.execute("ANALYZE big")
        c.execute("CREATE TABLE IF NOT EXISTS fresh (id int)")  # never analyzed
        if c.execute("SELECT count(*) FROM fresh").fetchone()[0] == 0:
            c.execute("INSERT INTO fresh SELECT generate_series(1, 5000)")
        c.execute("CREATE OR REPLACE VIEW big_view AS SELECT * FROM big")


def test_sampling_modes(client):
    make(client.dsn)
    df, info = fetch_with_info(client.dsn, "big", 2000)                    # estimate 30000 > limit: block sample from across the table
    assert info["sampled"] and 25000 < info["estimated_rows"] < 35000
    assert 300 < df.height <= 2000 and df["id"].max() > 10000               # drawn from across the table, not just its first pages
    df, info = fetch_with_info(client.dsn, "big", 100_000)                 # fits: read whole, no sampling
    assert not info["sampled"] and df.height == 30000
    df, info = fetch_with_info(client.dsn, "fresh", 1000)                  # never analyzed: first rows, and says so
    assert not info["sampled"] and info["estimated_rows"] is None and df.height == 1000
    df, info = fetch_with_info(client.dsn, "big_view", 1000)               # views can't be sampled: falls back cleanly
    assert not info["sampled"] and df.height == 1000
    with psycopg.connect(client.dsn) as c:                                  # still strictly read-only afterwards
        assert c.execute("SELECT count(*) FROM big").fetchone()[0] == 30000


def test_volume_check_ignores_samples():
    prof = lambda rows, sampled: {"rows": rows, "dup_rate": 0, "cols": {}, **({"source": {"sampled": True, "estimated_rows": 10**6}} if sampled else {})}
    df = pl.DataFrame({"a": range(100)})
    hist = [prof(1000, True) for _ in range(6)]
    assert not any(i.startswith("volume") for i in check(df, hist, source={"sampled": True, "estimated_rows": 10**6})[1])  # sample vs sample: skipped
    assert not any(i.startswith("volume") for i in check(df, hist)[1])                                                     # full read vs sampled history: nothing comparable
    assert any(i.startswith("volume") for i in check(df, [prof(1000, False) for _ in range(6)])[1])                       # unsampled still checked


def test_api_reports_sampling(client):
    make(client.dsn)
    ds = client.post("/datasets", json={"name": "sampled-big", "pg_dsn": client.dsn, "pg_table": "big", "row_limit": 2000}).json()["id"]
    assert client.post(f"/datasets/{ds}/run").status_code == 200
    run = client.get(f"/datasets/{ds}/runs").json()[0]
    assert run["sampled"] is True and run["rows"] <= 2000 and run["estimated_rows"] > 25000
    ds2 = client.post("/datasets", json={"name": "whole-big", "pg_dsn": client.dsn, "pg_table": "big"}).json()["id"]
    client.post(f"/datasets/{ds2}/run")
    assert client.get(f"/datasets/{ds2}/runs").json()[0]["sampled"] is False


def test_row_limit_is_bounded_and_editable(client):
    make(client.dsn)
    bad = lambda n: client.post("/datasets", json={"name": f"rl{n}", "pg_dsn": client.dsn, "pg_table": "big", "row_limit": n}).status_code
    assert bad(0) == 422 and bad(1_000_001) == 422 and bad(1_000_000) == 201
    ds = client.post("/datasets", json={"name": "rl-edit", "pg_dsn": client.dsn, "pg_table": "big"}).json()["id"]
    assert client.get(f"/datasets/{ds}").json()["row_limit"] == 100_000
    assert client.put(f"/datasets/{ds}", json={"name": "rl-edit", "pg_table": "big", "row_limit": 500}).status_code == 200
    client.post(f"/datasets/{ds}/run")
    assert client.get(f"/datasets/{ds}/runs").json()[0]["rows"] <= 500


def test_cost_estimate(client):
    from fastapi.testclient import TestClient
    make(client.dsn)
    mk = lambda name, **kw: client.post("/datasets", json={"name": name, "pg_dsn": client.dsn, "pg_table": "big", **kw}).json()["id"]
    ds = mk("cost-ds", row_limit=2000)
    r = client.get(f"/datasets/{ds}/cost").json()
    assert 25000 < r["estimated_rows"] < 35000 and r["row_width"] > 0 and r["table_bytes"] > 0 and r["from_stats"]
    assert r["sampled"] and r["limit"] == 2000 and r["at_limit"]["rows"] == 2000 and r["full"]["rows"] == r["estimated_rows"]
    assert r["at_limit"]["bytes"] < r["full"]["bytes"] and r["full"]["fits_row_limit"] and r["based_on"] is None and r["full"]["seconds"] is None
    assert client.get(f"/datasets/{ds}/cost?row_limit=100000").json()["sampled"] is False          # a bigger limit: reads it all
    assert client.get(f"/datasets/{ds}/cost?row_limit=0").status_code == 422
    client.post(f"/datasets/{ds}/run")                                                              # now there is something to extrapolate from
    with psycopg.connect(client.dsn) as c:
        assert c.execute("SELECT duration_ms FROM runs WHERE dataset_id=%s", (ds,)).fetchone()[0] >= 0
    r = client.get(f"/datasets/{ds}/cost").json()
    assert r["based_on"]["rows"] > 0 and r["full"]["seconds"] is not None and r["full"]["seconds"] >= r["at_limit"]["seconds"]
    # slow source: 100 s for the last run's rows pushes a full check past the 30 s timeout
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("UPDATE runs SET duration_ms = 100000 WHERE dataset_id=%s", (ds,))
    assert client.get(f"/datasets/{ds}/cost").json()["full"]["over_timeout"] is True
    # guard rails: not PostgreSQL, other team, bad table, no secrets echoed
    up = client.post("/datasets", json={"name": "cost-upload"}).json()["id"]
    assert client.get(f"/datasets/{up}/cost").status_code == 400
    assert client.get(f"/datasets/{ds}/cost", headers=client.keys["b"]).status_code == 404
    assert TestClient(client.app).get(f"/datasets/{ds}/cost").status_code == 401
    bad = client.post("/datasets", json={"name": "cost-bad", "pg_dsn": client.dsn, "pg_table": "nope"}).json()["id"]
    r = client.get(f"/datasets/{bad}/cost"); assert r.status_code == 502 and client.dsn not in r.text and "UndefinedTable" in r.text
    # a table too big for one hosted run: the full check is flagged as not fitting
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("CREATE TABLE IF NOT EXISTS huge (id int)")
        if c.execute("SELECT count(*) FROM huge").fetchone()[0] == 0:
            c.execute("INSERT INTO huge SELECT generate_series(1, 1200000)")
        c.execute("ANALYZE huge")
    hid = client.post("/datasets", json={"name": "cost-huge", "pg_dsn": client.dsn, "pg_table": "huge"}).json()["id"]
    r = client.get(f"/datasets/{hid}/cost").json()
    assert r["estimated_rows"] > 1_000_000 and r["full"]["fits_row_limit"] is False and r["sampled"] is True


def test_wide_rows_are_capped_by_bytes(client, monkeypatch):  # noqa: F811
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("CREATE TABLE IF NOT EXISTS wide (id int, blob text)")
        if c.execute("SELECT count(*) FROM wide").fetchone()[0] == 0:
            c.execute("INSERT INTO wide SELECT i, repeat(md5(i::text), 32) FROM generate_series(1, 4000) i")   # ~1 KB per row
        c.execute("ANALYZE wide")
    df, info = fetch_with_info(client.dsn, "wide", 100_000)                  # default budget: everything fits
    assert df.height == 4000 and not info["sampled"]
    monkeypatch.setenv("DQM_MAX_READ_MB", "1")                               # a 1 MB budget: about 1000 rows of this width
    df, info = fetch_with_info(client.dsn, "wide", 100_000)
    assert info["sampled"] and 0 < df.height <= 1100, df.height              # held to the budget, and honest that it is a sample
