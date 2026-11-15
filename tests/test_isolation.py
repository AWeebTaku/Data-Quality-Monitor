import io, os, subprocess, sys
import polars as pl, pytest
from tests.test_api import client  # noqa: F401  (fixture)
from dqm import isolated
from dqm.core import CheckError


# The memory/CPU ceilings (and the tests that prove them) are Linux-only; the two portability tests at the bottom run everywhere.
linux_only = pytest.mark.skipif(sys.platform != "linux", reason="RLIMIT_DATA ceilings are enforced on Linux only")


@pytest.fixture(autouse=True)
def child_process_mode(monkeypatch):
    monkeypatch.setenv("DQM_ISOLATE_UPLOADS", "1")        # the production default; the shared fixture turns it off for speed
    monkeypatch.setenv("DQM_CHILD_MEM_MB", "512")


def up(client, ds, name, data):  # noqa: F811
    return client.post(f"/datasets/{ds}/upload", files={"file": (name, io.BytesIO(data))})


@linux_only
def test_normal_uploads_work_in_a_child_process(client):  # noqa: F811
    ds = client.post("/datasets", json={"name": "iso-ok", "rules": [{"col": "a", "min": 0}], "key": ["a"]}).json()["id"]
    data = b"a,b\n1,x\n-2,y\n1,z\n"
    r = up(client, ds, "x.csv", data).json()
    path = os.path.join(os.environ.get("TMPDIR", "/tmp"), "iso_same.csv"); open(path, "wb").write(data)
    from dqm.core import check, load
    assert r["rows"] == 3 and r["issues"] == check(load(path), [], ["a"], None, None, [{"col": "a", "min": 0.0}])[1]   # same answer as in-process
    assert any("below min" in i for i in r["issues"])
    buf = io.BytesIO(); pl.DataFrame({"a": [1, 2, 3]}).write_parquet(buf)
    assert up(client, ds, "x.parquet", buf.getvalue()).json()["rows"] == 3
    assert up(client, ds, "x.csv", b"\xff\xfe\x00garbage,\"\n\"").status_code == 422        # unreadable: a clean error
    assert up(client, ds, "x.parquet", b"not parquet").status_code == 422


@linux_only
def test_a_decompression_bomb_cannot_take_the_service_down(client):  # noqa: F811
    ds = client.post("/datasets", json={"name": "iso-bomb"}).json()["id"]
    # 200 distinct 2 MB strings: ~400 MB once parsed, but they compress to a few hundred bytes each, so the file is tiny.
    # (Identical strings would not do: Parquet keeps repeats shared. Distinct-but-compressible ones are the real attack.)
    buf = io.BytesIO(); pl.DataFrame({"a": [f"{i:06d}" + "x" * 2_000_000 for i in range(200)]}).write_parquet(buf)
    assert len(buf.getvalue()) < 100_000
    r = up(client, ds, "bomb.parquet", buf.getvalue())
    assert r.status_code == 422 and "too large or too complex" in r.json()["detail"]
    assert client.get(f"/datasets/{ds}/runs").json() == []                                  # nothing recorded for it
    assert up(client, ds, "ok.csv", b"a\n1\n").status_code == 200                           # and the API is still serving


@linux_only
def test_child_gets_no_secrets_and_a_timeout_is_reported(client, monkeypatch):  # noqa: F811
    seen = {}
    real = subprocess.run
    def spy(*a, **k):
        seen.update(k); return real(*a, **k)
    monkeypatch.setattr(isolated.subprocess, "run", spy)
    ds = client.post("/datasets", json={"name": "iso-env"}).json()["id"]
    assert up(client, ds, "x.csv", b"a\n1\n").status_code == 200
    assert set(seen["env"]) == {"PATH"} and seen["cwd"] == "/"                              # no DQM_SECRET_KEY, no database address
    monkeypatch.setattr(isolated.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("x", 1)))
    r = up(client, ds, "y.csv", b"a\n1\n")
    assert r.status_code == 422 and "took too long" in r.json()["detail"]


def test_import_and_fallback_without_the_resource_module():
    """Windows has no `resource` module. The API imports this file, so a failed import there meant the service could not start at all."""
    import subprocess, sys
    r = subprocess.run([sys.executable, "-c", "import sys; sys.modules['resource'] = None; import dqm.isolated as m; assert m.resource is None; print('ok')"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "ok" in r.stdout, r.stderr


def test_child_still_runs_where_ceilings_are_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(isolated, "resource", None)                                    # as on Windows: no ceilings, no preexec_fn
    f = tmp_path / "x.csv"; f.write_text("a,b\n1,x\n-2,y\n")
    prof, issues = isolated.run(str(f), [], None, None, None, [{"col": "a", "min": 0}])
    assert prof["rows"] == 2 and any("below min" in i for i in issues)
    f.write_text("a\n" + "1\n" * 3); assert isolated.run(str(f), [], None, None, None, None)[0]["rows"] == 3
