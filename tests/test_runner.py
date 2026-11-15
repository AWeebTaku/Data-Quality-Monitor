import io, json, sys
import polars as pl, pytest
from tests.test_api import client  # noqa: F401  (fixture)


@pytest.fixture
def runner(client, monkeypatch):
    """Run the real CLI, with its HTTP calls routed into the in-process API."""
    import dqm.cli as cli
    def fake(method, url, key, body=None):
        r = client.request(method, url.split("8000")[-1] if "8000" in url else url.replace("http://api", ""),
                           json=body, headers={"Authorization": f"Bearer {key}"})
        if r.status_code >= 400:
            sys.exit(f"server said {r.status_code}")
        return r.json()
    monkeypatch.setattr(cli, "call", fake)
    monkeypatch.setenv("DQM_API_KEY", "key-a")

    def run(csv: str, ds: int, *flags, tmp_path):
        p = tmp_path / "d.csv"; p.write_text(csv)
        monkeypatch.setattr(sys, "argv", ["dqm", str(p), "--server", "http://api", "--dataset", str(ds), *flags])
        with pytest.raises(SystemExit) as e:
            cli.main()
        return e.value.code
    return run


def test_runner_sends_summary_only_and_server_learns_history(client, runner, tmp_path, monkeypatch, capsys):
    import dqm.api
    sent = []
    monkeypatch.setattr(dqm.api, "send", lambda to, subj, body: sent.append(body))
    ds = client.post("/datasets", json={"name": "byor", "alert_email": "a@b.c", "rules": [{"col": "amt", "min": 0}]}).json()["id"]
    rows = lambda n, nulls=0: "name,amt\n" + "".join(f"SECRETPERSON{i},{i % 50}\n" if i >= nulls else f",{i % 50}\n" for i in range(n))

    # dry run: prints the payload, sends nothing, and that payload holds no cell values
    assert runner(rows(300), ds, "--dry-run", tmp_path=tmp_path) == 0
    out = capsys.readouterr().out
    assert "SECRETPERSON" not in out and '"null_rate"' in out
    assert client.get(f"/datasets/{ds}/runs").json() == []

    for _ in range(3):  # three real runs build history on the server
        assert runner(rows(300), ds, tmp_path=tmp_path) == 0
    assert len(client.get(f"/datasets/{ds}/runs").json()) == 3
    stored = json.dumps(client.get(f"/datasets/{ds}/spec").json())
    assert "SECRETPERSON" not in stored

    # the runner now uses server-side history: a null spike in 'name' is flagged, and the rule from the server applies
    assert runner(rows(300, nulls=150) + "x,-5\n", ds, tmp_path=tmp_path) == 1
    issues = client.get(f"/datasets/{ds}/runs").json()[0]["issues"]
    assert any(i.startswith("missing") for i in issues) and any(i.startswith("range") for i in issues)
    assert len(sent) == 1  # alert emailed once


def test_runner_endpoints_are_scoped(client):
    from fastapi.testclient import TestClient
    ds = client.post("/datasets", json={"name": "scoped"}).json()["id"]
    good = {"profile": {"rows": 1, "dup_rate": 0, "cols": {}}, "issues": []}
    b = client.keys["b"]
    assert client.get(f"/datasets/{ds}/spec", headers=b).status_code == 404
    assert client.post(f"/datasets/{ds}/results", json=good, headers=b).status_code == 404
    anon = TestClient(client.app)
    assert anon.get(f"/datasets/{ds}/spec").status_code == 401 and anon.post(f"/datasets/{ds}/results", json=good).status_code == 401
    assert client.post(f"/datasets/{ds}/results", json={"profile": {"rows": "x"}, "issues": []}).status_code == 422
    assert "pg_dsn" not in client.get(f"/datasets/{ds}/spec").text
    assert client.post(f"/datasets/{ds}/results", json=good).status_code == 200


def test_profile_holds_no_exact_extremes():
    import numpy as np
    from dqm.core import check
    p, _ = check(pl.DataFrame({"x": np.arange(1000, dtype=float) + 0.123}), [])
    q = p["cols"]["x"]["q"]
    assert len(q) == 50 and 0.123 not in q and 999.123 not in q and min(q) > 0.123 and max(q) < 999.123   # a sketch of the shape, never the extremes
