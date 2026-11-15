"""Operational behaviour at first deploy and as history grows."""
import io, json, threading
import numpy as np, polars as pl, psycopg
from psycopg.conninfo import make_conninfo
from tests.test_api import client  # noqa: F401  (fixture)
from dqm.core import REF_RUNS


def test_many_processes_can_initialise_a_fresh_database_at_once(client, monkeypatch):  # noqa: F811
    """The API, the worker and dqm-admin all start together on a first deploy. Unlocked, concurrent CREATE ... IF NOT EXISTS collided
    in 35 of 40 attempts (duplicate key on pg_class)."""
    import dqm.api
    with psycopg.connect(client.dsn, autocommit=True) as c:
        c.execute("DROP DATABASE IF EXISTS racetest"); c.execute("CREATE DATABASE racetest")
    race_dsn = make_conninfo(client.dsn, dbname="racetest")
    monkeypatch.setenv("DQM_DB_DSN", race_dsn)
    for attempt in range(3):
        with psycopg.connect(race_dsn, autocommit=True) as c:
            c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        errors = []
        def init():
            try:
                dqm.api.init_schema()
            except Exception as e:
                errors.append(f"{type(e).__name__}: {e}"[:100])
        threads = [threading.Thread(target=init) for _ in range(8)]
        [t.start() for t in threads]; [t.join() for t in threads]
        assert errors == [], errors
    with psycopg.connect(race_dsn) as c:
        assert {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'")} >= {"teams", "datasets", "runs", "email_log"}


def test_sketches_are_dropped_once_they_age_out_of_the_reference_window(client):  # noqa: F811
    """Drift reads only the newest REF_RUNS sketches; keeping all of them made a 200-column table load 13 MB of history per run."""
    rng = np.random.default_rng(1)
    ds = client.post("/datasets", json={"name": "sketch-window"}).json()["id"]
    def upload(mean):
        buf = io.BytesIO(); pl.DataFrame({"a": rng.normal(mean, 1, 400), "b": rng.normal(0, 1, 400)}).write_csv(buf)
        return client.post(f"/datasets/{ds}/upload", files={"file": ("x.csv", io.BytesIO(buf.getvalue()))}).json()
    for _ in range(REF_RUNS + 6):
        upload(0)
    with psycopg.connect(client.dsn) as c:
        rows = c.execute("SELECT id, profile FROM runs WHERE dataset_id=%s ORDER BY id", (ds,)).fetchall()
    has_q = [any("q" in col for col in p["cols"].values()) for _, p in rows]
    assert has_q == [False] * 6 + [True] * REF_RUNS, has_q                   # only the newest 14 keep their sketches
    assert all(p["cols"]["a"]["dtype"] == "Float64" and "null_rate" in p["cols"]["a"] for _, p in rows)   # everything else about a run is kept
    old, new = len(json.dumps(rows[0][1])), len(json.dumps(rows[-1][1]))
    assert old < new / 2, (old, new)
    spec = client.get(f"/datasets/{ds}/spec").json()["profiles"]
    assert sum("q" in p["cols"]["a"] for p in spec) == REF_RUNS
    q = rows[-1][1]["cols"]["a"]["q"]
    assert len(q) == 50 and all(float(f"{x:.6g}") == x for x in q)             # stored at six significant digits
    assert any(i.startswith("drift") for i in upload(5)["issues"])             # and drift still sees a real shift against the retained window
