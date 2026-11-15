"""The CLI is what cron and CI call: exit 0 = fine, 1 = issues found, 2 = it could not run. Never a traceback, never a corrupt state file."""
import json, os, subprocess, sys
import pytest



def run(*args, cwd, env=None):
    e = {**os.environ, **(env or {})}
    e = {k: v for k, v in e.items() if v is not None}                                     # env={"X": None} removes X
    return subprocess.run([sys.executable, "-c", "from dqm.cli import main; main()", *args], cwd=cwd, capture_output=True, text=True, env=e)


@pytest.fixture
def d(tmp_path):
    (tmp_path / "ok.csv").write_text("id,amount\n1,10\n2,20\n")
    (tmp_path / "bad.csv").write_text("id,amount\n1,10\n2,-5\n")
    (tmp_path / "rules.json").write_text('[{"col": "amount", "min": 0}]')
    return tmp_path


def test_exit_codes(d):
    assert run("ok.csv", "--rules", "rules.json", cwd=d).returncode == 0
    r = run("bad.csv", "--rules", "rules.json", cwd=d)
    assert r.returncode == 1 and "below min" in r.stdout                                  # issues found: 1, on stdout
    for args, needle in [(["missing.csv"], "file not found"), (["ok.csv", "--rules", "nope.json"], "nope.json"),
                         (["ok.csv", "--server", "http://127.0.0.1:1", "--dataset", "1"], "cannot reach the server"),
                         (["--pg-table", "public.t"], "DQM_PG_DSN"), (["ok.csv", "--ts-col", "id"], "go together")]:
        r = run(*args, cwd=d, env={"DQM_PG_DSN": None} if "--pg-table" in args else None)
        assert r.returncode == 2 and "Traceback" not in r.stderr, (args, r.returncode, r.stderr[-200:])      # could not run: 2, one line, no traceback
        assert needle in r.stderr or needle in r.stdout, (args, r.stderr)
    (d / "notjson.json").write_text("{nope")
    r = run("ok.csv", "--rules", "notjson.json", cwd=d)
    assert r.returncode == 2 and "not valid JSON" in r.stderr and "Traceback" not in r.stderr
    (d / "wide.csv").write_text(",".join(f"c{i}" for i in range(2500)) + "\n" + ",".join("1" for _ in range(2500)) + "\n")
    r = run("wide.csv", cwd=d)
    assert r.returncode == 2 and "more than the limit" in r.stderr                       # a data problem the tool can't check: error, not 'issues'


def test_debug_flag_shows_the_traceback(d):
    r = run("missing.csv", cwd=d, env={"DQM_DEBUG": "1"})
    assert r.returncode != 0 and "Traceback" in r.stderr


def test_state_file_is_atomic_bounded_and_self_healing(d):
    for _ in range(3):
        run("ok.csv", cwd=d)
    state = json.loads((d / "dqm_state.json").read_text()); assert len(state) == 3
    assert not (d / "dqm_state.json.tmp").exists()                                        # temp file renamed away, never left behind
    (d / "dqm_state.json").write_text('[{"rows": 1')                                      # an interrupted write from an older version
    r = run("ok.csv", cwd=d)
    assert r.returncode == 0 and "unreadable" in r.stderr and (d / "dqm_state.json.corrupt").exists()   # set aside, run proceeds
    assert len(json.loads((d / "dqm_state.json").read_text())) == 1
    (d / "dqm_state.json").write_text('{"not": "a list"}')
    assert run("ok.csv", cwd=d).returncode == 0                                           # wrong shape is treated the same way
    (d / "dqm_state.json").write_text(json.dumps([{"rows": 2, "dup_rate": 0, "cols": {}}] * 200))
    run("ok.csv", cwd=d)
    assert len(json.loads((d / "dqm_state.json").read_text())) == 60                      # grows no further than the checks can use


def test_runner_reads_a_private_database_the_hosted_service_would_refuse(d):
    import tempfile, shutil, pgserver, psycopg
    data_dir = tempfile.mkdtemp(); srv = pgserver.get_server(data_dir)
    try:
        dsn = srv.get_uri()                                                               # a unix socket: as private as an address gets
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute("CREATE TABLE t (id int, amount int)"); c.execute("INSERT INTO t VALUES (1, 10), (2, -5)")
        env = {"DQM_PG_DSN": dsn, "DQM_ALLOW_PRIVATE_SOURCES": None}                      # hosted-service policy fully on
        r = run("--pg-table", "t", "--rules", "rules.json", cwd=d, env=env)
        assert r.returncode == 1 and "below min" in r.stdout, r.stderr                    # the runner connects; it is the customer's own database
        from dqm.pg import UnsafeSource, fetch_with_info
        old = os.environ.pop("DQM_ALLOW_PRIVATE_SOURCES", None)
        try:
            with pytest.raises(UnsafeSource):
                fetch_with_info(dsn, "t")                                                 # while the hosted path still refuses the same string
        finally:
            if old is not None: os.environ["DQM_ALLOW_PRIVATE_SOURCES"] = old
        r = run("--pg-table", "nope", cwd=d, env=env)
        assert r.returncode == 2 and "UndefinedTable" in r.stderr and "Traceback" not in r.stderr and dsn not in r.stderr
    finally:
        srv.cleanup(); shutil.rmtree(data_dir, ignore_errors=True)
