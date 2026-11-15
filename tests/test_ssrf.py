import socket, pytest, psycopg
from tests.test_api import client  # noqa: F401  (fixture)
from dqm.pg import UnsafeSource, safe_dsn


@pytest.fixture(autouse=True)
def hosted_mode(monkeypatch):
    monkeypatch.delenv("DQM_ALLOW_PRIVATE_SOURCES", raising=False)  # the production default


BAD_ADDRESSES = ["postgresql://u@127.0.0.1/db", "postgresql://u@localhost/db", "postgresql://u@10.1.2.3/db", "postgresql://u@192.168.0.9/db",
                 "postgresql://u@172.16.5.5/db", "postgresql://u@169.254.169.254/db", "postgresql://u@[::1]/db", "postgresql://u@0.0.0.0/db",
                 "postgresql://u@[::ffff:127.0.0.1]/db", "postgresql://u@100.64.0.1/db", "postgresql://u@db/db?host=/var/run/postgresql",
                 "host=/var/run/postgresql dbname=x", "postgresql://u@8.8.8.8,127.0.0.1/db"]
BAD_OPTIONS = ["sslrootcert=/etc/passwd", "sslcert=/etc/shadow", "passfile=/root/.pgpass", "service=prod", "options=-c%20default_transaction_read_only=off",
               "target_session_attrs=any", "sslkey=/x", "krbsrvname=x"]


@pytest.mark.parametrize("dsn", BAD_ADDRESSES)
def test_private_and_local_hosts_refused(dsn):
    with pytest.raises(UnsafeSource):
        safe_dsn(dsn)


@pytest.mark.parametrize("opt", BAD_OPTIONS)
def test_file_and_session_options_refused(opt):
    with pytest.raises(UnsafeSource, match="not allowed|not a valid"):  # rejected either way; a malformed value fails parsing first
        safe_dsn(f"postgresql://u@93.184.216.34/db?{opt}")


def test_public_host_allowed_and_pinned(monkeypatch):
    assert "hostaddr=93.184.216.34" in safe_dsn("postgresql://u:pw@93.184.216.34:5433/db?sslmode=require")
    # a hostname is resolved once, checked, and the connection is pinned to that address (no second DNS lookup to rebind)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 5432))])
    out = safe_dsn("postgresql://u@db.example.test/db")
    assert "hostaddr=93.184.216.34" in out and "host=db.example.test" in out
    # every address a name resolves to must be public
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 5432)), (2, 1, 6, "", ("10.0.0.7", 5432))])
    with pytest.raises(UnsafeSource):
        safe_dsn("postgresql://u@mixed.example.test/db")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror()))
    with pytest.raises(UnsafeSource, match="could not be resolved"):
        safe_dsn("postgresql://u@nonexistent.example.test/db")
    with pytest.raises(UnsafeSource, match="not a valid"):
        safe_dsn("this is not a dsn ===")


def test_self_hosted_flag_allows_private_but_still_whitelists_keys(monkeypatch):
    monkeypatch.setenv("DQM_ALLOW_PRIVATE_SOURCES", "1")
    assert "10.1.2.3" in safe_dsn("postgresql://u@10.1.2.3/db")
    with pytest.raises(UnsafeSource, match="not allowed"):
        safe_dsn("postgresql://u@10.1.2.3/db?sslrootcert=/etc/passwd")


def test_api_refuses_the_service_own_database(client):  # noqa: F811
    own = client.dsn                                                     # a tenant registering the service's own database
    assert client.post("/datasets", json={"name": "grab", "pg_dsn": own, "pg_table": "teams"}).status_code == 422
    bad = client.post("/datasets", json={"name": "meta", "pg_dsn": "postgresql://u@169.254.169.254/db", "pg_table": "t"})
    assert bad.status_code == 422 and "private or local" in bad.json()["detail"] and "169.254" not in bad.json()["detail"]
    r = client.post("/datasets", json={"name": "files", "pg_dsn": "postgresql://u@93.184.216.34/db?sslrootcert=/etc/passwd", "pg_table": "t"})
    assert r.status_code == 422 and "sslrootcert" in r.json()["detail"]
    assert "grab" not in client.get("/datasets").text and "meta" not in client.get("/datasets").text      # nothing saved
    ok = client.post("/datasets", json={"name": "fine", "pg_dsn": "postgresql://u@93.184.216.34/db", "pg_table": "t"})
    assert ok.status_code == 201                                         # a public address is accepted
    assert client.put(f"/datasets/{ok.json()['id']}", json={"name": "fine", "pg_dsn": own, "pg_table": "teams"}).status_code == 422  # and not via edit either


def test_policy_is_rechecked_at_run_time(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DQM_ALLOW_PRIVATE_SOURCES", "1")                  # saved while the operator allowed private sources
    ds = client.post("/datasets", json={"name": "later", "pg_dsn": client.dsn, "pg_table": "src"}).json()["id"]
    assert client.post(f"/datasets/{ds}/run").status_code == 200
    monkeypatch.delenv("DQM_ALLOW_PRIVATE_SOURCES")                       # operator tightens the policy: stored sources stop working
    r = client.post(f"/datasets/{ds}/run")
    assert r.status_code == 422 and ("private or local" in r.text or "unix sockets" in r.text) and client.dsn not in r.text
    assert client.get(f"/datasets/{ds}/cost").status_code == 422
