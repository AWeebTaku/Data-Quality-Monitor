"""Read-only PostgreSQL source. Never issues anything but SELECT; session is read-only server-side.

Cost control: at most `limit` rows are read. Small tables are read whole. For larger ones the planner's row estimate
(pg_class.reltuples, no scan) sizes a TABLESAMPLE SYSTEM block sample, so the rows come from all over the table instead of
only its first pages. If the table was never analyzed or can't be sampled (views), it falls back to the first `limit` rows."""
import ipaddress, os, socket

import polars as pl
import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

# A hosted service connects to addresses its tenants type in, so the connection string is untrusted input:
#  - only plain connection keys (no sslrootcert/passfile/service/options: those read server files or change session settings);
#  - the host must resolve only to public addresses (not loopback, private ranges, link-local/cloud metadata, or a unix socket),
#    and we then connect to the address we checked (hostaddr), so DNS can't change its answer between check and connect.
# Self-hosted inside your own network: DQM_ALLOW_PRIVATE_SOURCES=1 skips the address checks (the key whitelist always applies).
class UnsafeSource(ValueError):
    """The connection string is not allowed. The message is safe to show to the user."""


ALLOWED_KEYS = {"host", "port", "dbname", "user", "password", "sslmode", "connect_timeout"}


def safe_dsn(dsn: str) -> str:
    """Validate an untrusted connection string and return one pinned to the checked IP. Raises UnsafeSource (message is safe to show)."""
    try:
        d = conninfo_to_dict(dsn)
    except psycopg.ProgrammingError:
        raise UnsafeSource("that is not a valid PostgreSQL connection string") from None
    extra = sorted(set(d) - ALLOWED_KEYS)
    if extra:
        raise UnsafeSource(f"connection option(s) not allowed: {', '.join(extra)}. Allowed: {', '.join(sorted(ALLOWED_KEYS))}")
    host = d.get("host") or ""
    if not host:
        raise UnsafeSource("the connection string needs a host")
    if os.environ.get("DQM_ALLOW_PRIVATE_SOURCES") == "1":
        return make_conninfo(**d)
    if "," in host or host.startswith("/"):
        raise UnsafeSource("host must be a single hostname or IP address (unix sockets are not allowed)")
    try:
        ips = {a[4][0].split("%")[0] for a in socket.getaddrinfo(host, int(d.get("port") or 5432), type=socket.SOCK_STREAM)}
    except (socket.gaierror, ValueError):
        raise UnsafeSource("the database host could not be resolved") from None
    for ip in ips:
        a = ipaddress.ip_address(ip)
        a = a.ipv4_mapped or a if isinstance(a, ipaddress.IPv6Address) else a
        if not a.is_global:
            raise UnsafeSource("the database host resolves to a private or local address, which hosted runs may not connect to "
                             "(use your own runner for databases inside your network)")
    return make_conninfo(**d, hostaddr=sorted(ips)[0])


def fetch_with_info(dsn: str, table: str, limit: int = 100_000, timeout_ms: int = 30_000, enforce_policy: bool = True) -> tuple[pl.DataFrame, dict]:
    """table may be 'schema.table'. Returns (rows, {"sampled": bool, "estimated_rows": int | None}).
    enforce_policy applies safe_dsn() to the connection string. The hosted service needs it (tenants type the address); the CLI runner must
    not use it: the person running it owns the database, which is usually on a private address, and that is the point of a runner."""
    ident = sql.Identifier(*table.split("."))
    with psycopg.connect(safe_dsn(dsn) if enforce_policy else dsn, options=f"-c default_transaction_read_only=on -c statement_timeout={int(timeout_ms)}") as c:
        row = c.execute("SELECT reltuples::bigint FROM pg_class WHERE oid = to_regclass(%s)", (ident.as_string(c),)).fetchone()
        est = row[0] if row and row[0] and row[0] > 0 else None  # -1 / 0: never analyzed, or not a plain table
        try:  # rows are held in memory, so bound the bytes too: wide rows (big text/json columns) must not exhaust the API process
            width = c.execute(sql.SQL("EXPLAIN (FORMAT JSON) SELECT * FROM {}").format(ident)).fetchone()[0][0]["Plan"]["Plan Width"]
            limit = min(limit, max(1000, int(float(os.environ.get("DQM_MAX_READ_MB", 1000)) * 1e6 // max(int(width), 1))))
        except psycopg.Error:
            c.rollback()
        cur, sampled = None, False
        if est and est > limit:
            pct = min(100.0, limit / est * 100)  # expected rows = limit. (Oversampling then cutting with LIMIT would drop the table's later pages whenever the lumpy block sample overshoots.)
            try:
                cur = c.execute(sql.SQL("SELECT * FROM {} TABLESAMPLE SYSTEM ({}) LIMIT {}").format(ident, sql.Literal(pct), limit))
                sampled = True
            except psycopg.errors.WrongObjectType:  # foreign table etc.
                c.rollback()
        if cur is None:
            cur = c.execute(sql.SQL("SELECT * FROM {} LIMIT {}").format(ident, limit))  # ponytail: first rows in physical order
        cols = [d.name for d in cur.description]
        df = pl.DataFrame(cur.fetchall(), schema=cols, orient="row", infer_schema_length=None)
        return df, {"sampled": sampled, "estimated_rows": est}


def fetch(dsn: str, table: str, limit: int = 100_000, timeout_ms: int = 30_000) -> pl.DataFrame:
    return fetch_with_info(dsn, table, limit, timeout_ms)[0]


DEFAULT_TIMEOUT_S = 30  # fetch()'s statement_timeout


def estimate(dsn: str, table: str, timeout_ms: int = 10_000) -> dict:
    """What reading this table would involve, without reading it: planner row estimate and width, size on disk.
    EXPLAIN without ANALYZE plans the query but runs nothing."""
    ident = sql.Identifier(*table.split("."))
    with psycopg.connect(safe_dsn(dsn), options=f"-c default_transaction_read_only=on -c statement_timeout={int(timeout_ms)}") as c:
        plan = c.execute(sql.SQL("EXPLAIN (FORMAT JSON) SELECT * FROM {}").format(ident)).fetchone()[0][0]["Plan"]
        row = c.execute("SELECT reltuples::bigint, pg_relation_size(oid) FROM pg_class WHERE oid = to_regclass(%s)", (ident.as_string(c),)).fetchone()
    from_stats = bool(row and row[0] and row[0] > 0)
    return {"estimated_rows": int(row[0]) if from_stats else int(plan["Plan Rows"]), "from_stats": from_stats,
            "row_width": int(plan["Plan Width"]), "table_bytes": int(row[1]) if row else None}
