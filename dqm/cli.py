"""Exit status, for cron and CI: 0 = checks passed, 1 = checks found issues, 2 = the tool could not run (message on stderr)."""
import argparse, json, os, sys, urllib.error, urllib.request
from pathlib import Path
from .core import CheckError, check, load

KEEP = 60  # profiles kept in the local state file: all the checks ever look at (the server keeps the same window)


EPILOG = """examples:
  dqm orders.csv                                  check a file; history is kept in dqm_state.json next to where you run it
  dqm orders.parquet --key order_id --ts-col created_at --max-age-hours 24
  DQM_PG_DSN=postgresql://readonly@host/db dqm --pg-table public.orders
  dqm orders.csv --rules rules.json --json        value rules, machine-readable output
runner mode (data stays on this machine; only the result is uploaded):
  DQM_API_KEY=<team key> dqm orders.csv --server https://dqm.example.com --dataset 7
  add --dry-run to print exactly what would be sent and send nothing
environment: DQM_PG_DSN (PostgreSQL connection string), DQM_API_KEY (team key), DQM_DEBUG=1 (show tracebacks)
exit status: 0 = checks passed, 1 = checks found issues, 2 = the tool could not run"""


def fail(msg: str):
    print(f"dqm: error: {msg}", file=sys.stderr)
    sys.exit(2)


def explain(e: BaseException) -> str:
    """One line for the person running this, no traceback. DQM_DEBUG=1 shows the traceback instead."""
    if isinstance(e, FileNotFoundError):
        return f"file not found: {e.filename or str(e).split(': ')[-1]}"
    if isinstance(e, ModuleNotFoundError) and e.name == "psycopg":
        return "reading PostgreSQL needs its driver: pip install 'dqm[pg]'"
    if isinstance(e, KeyError) and e.args == ("DQM_PG_DSN",):
        return "set DQM_PG_DSN to the PostgreSQL connection string"
    if isinstance(e, json.JSONDecodeError):
        return f"not valid JSON: {e}"
    if isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError)):
        return f"cannot reach the server: {getattr(e, 'reason', e)}"
    return f"{type(e).__name__}: {str(e).splitlines()[0] if str(e) else 'no details'}"  # first line only: never a connection string


def load_state(sp: Path) -> list:
    if not sp.exists():
        return []
    try:
        h = json.loads(sp.read_text())
        if isinstance(h, list):
            return h
    except (OSError, ValueError):
        pass
    aside = sp.with_name(sp.name + ".corrupt")  # one unreadable file must not fail every future run
    os.replace(sp, aside)
    print(f"dqm: warning: {sp} was unreadable; moved to {aside}, starting with no history", file=sys.stderr)
    return []


def save_state(sp: Path, hist: list):
    tmp = sp.with_name(sp.name + ".tmp")  # write beside, then rename: an interrupted run cannot leave a half-written state file
    tmp.write_text(json.dumps(hist[-KEEP:]))
    os.replace(tmp, sp)


def call(method: str, url: str, key: str, body: dict | None = None):
    r = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        return json.load(urllib.request.urlopen(r, timeout=60))
    except urllib.error.HTTPError as e:
        fail(f"the server said {e.code}: {e.read().decode(errors='replace')[:300]}")


def checked(*a):
    try:
        return check(*a)
    except CheckError as e:
        fail(f"cannot check this data: {e}")


def main():
    try:
        run()
    except SystemExit:
        raise
    except Exception as e:
        if os.environ.get("DQM_DEBUG") == "1":
            raise
        fail(explain(e))


def run():
    a = argparse.ArgumentParser(prog="dqm", description="Run data quality checks on a CSV/Parquet file or a PostgreSQL table.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=EPILOG)
    a.add_argument("file", nargs="?", help="CSV or Parquet file (or use --pg-table)")
    a.add_argument("--pg-table", help="read this table instead (connection string from env DQM_PG_DSN, read-only session)")
    a.add_argument("--row-limit", type=int, default=100_000)
    a.add_argument("--state", default="dqm_state.json", help="local mode: history file (only file written)")
    a.add_argument("--key", nargs="*", help="columns defining a unique record")
    a.add_argument("--ts-col"); a.add_argument("--max-age-hours", type=float)
    a.add_argument("--rules", help='JSON file: [{"col":"fare","min":0,"max":500,"allowed":[..],"regex":"..","max_rate":0.01}]')
    a.add_argument("--server", help="runner mode: service URL. Reads data locally, sends only the profile + issues (key in env DQM_API_KEY)")
    a.add_argument("--dataset", type=int, help="runner mode: dataset id")
    a.add_argument("--dry-run", action="store_true", help="runner mode: print exactly what would be sent, send nothing")
    a.add_argument("--json", action="store_true")
    o = a.parse_args()
    if not o.server and bool(o.ts_col) != (o.max_age_hours is not None):
        a.error("--ts-col and --max-age-hours go together")
    if bool(o.file) == bool(o.pg_table):
        a.error("give a file or --pg-table")
    if bool(o.server) != bool(o.dataset):
        a.error("--server and --dataset go together")
    rules = json.loads(Path(o.rules).read_text()) if o.rules else None  # fail on a bad rules file before reading any data
    if o.pg_table:
        from .pg import fetch_with_info
        dsn = os.environ.get("DQM_PG_DSN") or fail("set DQM_PG_DSN to the PostgreSQL connection string")
        df, src = fetch_with_info(dsn, o.pg_table, o.row_limit, enforce_policy=False)  # your own database: no hosted-service address policy
    else:
        df, src = load(o.file), None

    if o.server:  # runner mode: settings and history come from the service; data never leaves this machine
        k, base = os.environ.get("DQM_API_KEY", ""), f"{o.server.rstrip('/')}/datasets/{o.dataset}"
        spec = call("GET", f"{base}/spec", k)
        prof, issues = checked(df, spec["profiles"], spec["key"], spec["ts_col"], spec["max_age_hours"], spec["rules"], src)
        payload = {"profile": prof, "issues": issues}
        if o.dry_run:
            print(json.dumps(payload, indent=1))
        else:
            call("POST", f"{base}/results", k, payload)
    else:
        sp = Path(o.state)
        hist = load_state(sp)
        prof, issues = checked(df, hist, o.key, o.ts_col, o.max_age_hours, rules, src)
        save_state(sp, hist + [prof])
    if not (o.server and o.dry_run):
        print(json.dumps(issues) if o.json else "\n".join(issues) or "OK")
    sys.exit(1 if issues else 0)
