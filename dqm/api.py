import hashlib, json, logging, os, re, tempfile, time
from typing import Annotated
from contextlib import asynccontextmanager
import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
import polars as pl
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from . import alerts, crypt, envfile, isolated, limits
from .core import MAX_COLUMNS, REF_RUNS, CheckError, check, load
from .mail import send
from .pg import DEFAULT_TIMEOUT_S, UnsafeSource, estimate, fetch_with_info, safe_dsn

envfile.load()  # settings from ./.env, if there is one (see README step 4)

MAX_ROW_LIMIT = 1_000_000  # most rows one hosted run may read
GRACE = 1.5  # ponytail: flat 50% slack on the expected cadence; per-dataset grace if feeds jitter more

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (id serial PRIMARY KEY, name text UNIQUE NOT NULL, key_hash text UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS datasets (id serial PRIMARY KEY, name text NOT NULL, config jsonb NOT NULL);
CREATE TABLE IF NOT EXISTS runs (id serial PRIMARY KEY, dataset_id int NOT NULL REFERENCES datasets ON DELETE CASCADE,
  at timestamptz NOT NULL DEFAULT now(), profile jsonb NOT NULL, issues jsonb NOT NULL);
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS next_run_at timestamptz;
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS last_error text;
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS missed_alerted_at timestamptz;
CREATE TABLE IF NOT EXISTS email_recipients (team_id int NOT NULL REFERENCES teams ON DELETE CASCADE, email text NOT NULL, confirmed_at timestamptz, PRIMARY KEY (team_id, email));
CREATE TABLE IF NOT EXISTS email_suppressed (email text PRIMARY KEY, at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS email_log (id serial PRIMARY KEY, team_id int NOT NULL REFERENCES teams ON DELETE CASCADE, email text NOT NULL, kind text NOT NULL, at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS email_log_recent ON email_log (team_id, kind, at);
ALTER TABLE runs ALTER COLUMN profile DROP NOT NULL;  -- failed runs have no profile
ALTER TABLE runs ADD COLUMN IF NOT EXISTS error text;
ALTER TABLE runs ADD COLUMN IF NOT EXISTS duration_ms int;  -- read + check time of hosted runs, for cost estimates
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS team_id int REFERENCES teams ON DELETE CASCADE;
ALTER TABLE datasets DROP CONSTRAINT IF EXISTS datasets_name_key;
CREATE UNIQUE INDEX IF NOT EXISTS datasets_team_name ON datasets (team_id, name);
"""


QUOTA_LOCK = 7466002  # first half of the per-team advisory lock key
SCHEMA_LOCK = 7466001  # arbitrary constant: "everyone who sets up the schema takes this first"


def init_schema():
    """Create/upgrade tables. Safe to call from many processes at once: concurrent CREATE ... IF NOT EXISTS on a fresh database
    collides (the API, the worker and dqm-admin all start together on a first deploy), so they take turns."""
    with db() as c:
        c.execute("SELECT pg_advisory_lock(%s)", (SCHEMA_LOCK,))
        try:
            c.execute(SCHEMA)
        finally:
            c.execute("SELECT pg_advisory_unlock(%s)", (SCHEMA_LOCK,))


def db():
    dsn = os.environ.get("DQM_DB_DSN")
    if not dsn:
        raise RuntimeError('DQM_DB_DSN is not set: put it in a .env file in the project folder (cp .env.example .env) and run from that folder')
    return psycopg.connect(dsn, row_factory=dict_row, autocommit=True)


@asynccontextmanager
async def lifespan(_):
    if alerts.verification_on() and not alerts.public_url():
        raise RuntimeError("set DQM_PUBLIC_URL (the dashboard's address, used in confirmation links) or DQM_ALERT_VERIFICATION=off")
    crypt._f()  # fail at startup, not on the first request, if the key is missing
    init_schema()
    with db() as c:
        encrypt_legacy(c)
    yield


def encrypt_legacy(c):
    """Encrypt any DSN still stored as plaintext (rows from before encryption existed)."""
    for r in c.execute("SELECT id, config FROM datasets WHERE config->>'pg_dsn' IS NOT NULL AND config->>'pg_dsn' NOT LIKE 'enc:%'").fetchall():
        r["config"]["pg_dsn"] = crypt.encrypt(r["config"]["pg_dsn"])
        c.execute("UPDATE datasets SET config=%s WHERE id=%s", (json.dumps(r["config"]), r["id"]))


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()  # keys are 256-bit random, so a fast hash is enough


def _too_many(retry: float):
    return HTTPException(429, "too many requests", headers={"Retry-After": str(int(retry))})


def client_ip(request: Request) -> str | None:
    """Who is calling, for rate limits. Directly exposed: the socket address. Behind the dashboard or a reverse proxy
    (DQM_TRUST_FORWARDED=1) every call comes from the proxy's one address, so use the address it recorded: the LAST X-Forwarded-For
    entry, which the proxy itself appended. None means the caller can't be told apart, and then per-client limits are skipped
    rather than shared (otherwise anyone could lock every visitor out by failing sign-in)."""
    if os.environ.get("DQM_TRUST_FORWARDED") == "1":
        return request.headers.get("x-forwarded-for", "").split(",")[-1].strip() or None
    return request.client.host if request.client else "?"


def team(request: Request, authorization: str | None = Header(None)) -> int:
    """`Authorization: Bearer <team key>` -> team id. Limits: failed attempts per client IP, requests per team."""
    ip = client_ip(request)
    if ip and limits.count(f"fail:{ip}") >= limits.env("DQM_AUTH_FAIL_PER_MIN", 20):
        raise _too_many(60)
    if authorization and authorization.startswith("Bearer "):
        with db() as c:
            row = c.execute("SELECT id FROM teams WHERE key_hash=%s", (key_hash(authorization[7:].strip()),)).fetchone()
        if row:
            if retry := limits.hit(f"team:{row['id']}", limits.env("DQM_RATE_PER_MIN", 120)):
                raise _too_many(retry)
            return row["id"]
    if ip:
        limits.record(f"fail:{ip}")
    raise HTTPException(401, "invalid or missing API key", headers={"WWW-Authenticate": "Bearer"})


def heavy(tid: int = Depends(team)) -> int:
    """Endpoints that read a whole dataset (run, upload) get a tighter per-team limit."""
    if retry := limits.hit(f"heavy:{tid}", limits.env("DQM_HEAVY_PER_MIN", 10)):
        raise _too_many(retry)
    return tid


app = FastAPI(title="Data Quality Monitor", lifespan=lifespan)


class BodyLimit:
    """Refuse oversized request bodies before they are read. FastAPI reads (and parses) a body before it checks who sent it, so without this
    anyone, signed in or not, can make the server buffer hundreds of MB (a 400 MB JSON body took it to 1.6 GB). Uploads get the upload limit
    (plus multipart overhead), everything else DQM_MAX_JSON_KB (4096: a 2,000-column runner result is about 2.5 MB). Enforced on the
    Content-Length header up front, and on the bytes actually received for chunked bodies that declare none: past the limit the body is
    ended early, whatever the app then says about the truncated input is discarded, and the client gets 413."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        cap = int(limits.env("DQM_MAX_UPLOAD_MB", 50) * 1e6 + 1e6) if scope["path"].endswith("/upload") else int(limits.env("DQM_MAX_JSON_KB", 4096) * 1024)
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > cap:
            return await self._refuse(send)
        seen, exceeded = 0, False

        async def counted():
            nonlocal seen, exceeded
            msg = await receive()
            if msg["type"] == "http.request":
                if exceeded:
                    return {"type": "http.request", "body": b"", "more_body": False}
                seen += len(msg.get("body", b""))
                if seen > cap:  # stop feeding the app; it will see a short body and fail however it likes
                    exceeded = True
                    return {"type": "http.request", "body": b"", "more_body": False}
            return msg

        async def watching(msg):
            if not exceeded:
                await send(msg)

        await self.app(scope, counted, watching)
        if exceeded:
            await self._refuse(send)

    @staticmethod
    async def _refuse(send):
        body = b'{"detail": "request body too large"}'
        await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})


@app.exception_handler(RequestValidationError)
async def _invalid(request: Request, exc: RequestValidationError):
    """422 without the default's echo of what was submitted: it cannot serialize NaN (a 500 instead of a 422), and a rejected field may be a secret."""
    return JSONResponse(status_code=422, content={"detail": [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]})


app.add_middleware(BodyLimit)


@app.middleware("http")
async def _headers(request: Request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Cache-Control"] = "no-store"  # responses hold one team's data; never let a shared cache keep them
    return r


Bound = Annotated[float, Field(allow_inf_nan=False)] | str  # a number, or an ISO date string such as "2024-06-30"


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo such as "mxa" must be an error, not a rule quietly weaker than intended
    col: str = Field(min_length=1, max_length=200)
    min: Bound | None = None
    max: Bound | None = None
    allowed: list[Bound] | None = Field(None, min_length=1, max_length=1000)
    regex: str | None = Field(None, max_length=500)
    max_rate: float = Field(0.0, ge=0, le=1, allow_inf_nan=False)  # tolerated fraction of violations

    @model_validator(mode="after")
    def _sensible(self):
        if self.min is None and self.max is None and self.allowed is None and not self.regex:
            raise ValueError("a rule needs at least one of min, max, allowed, regex (otherwise it checks nothing)")
        if isinstance(self.min, (int, float)) and isinstance(self.max, (int, float)) and self.min > self.max:
            raise ValueError("min is greater than max, so every value would be flagged")
        return self

    @field_validator("regex")
    @classmethod
    def _regex_compiles(cls, v):
        if v:
            try:
                pl.Series([""]).str.contains(v)  # the engine that will run it
            except Exception:
                raise ValueError("not a valid regular expression")
        return v


ONE_ADDRESS = re.compile(r"^[^@\s,;<>()\[\]\\\"']{1,64}@[A-Za-z0-9.-]+\.[A-Za-z0-9-]+$")
RUN_RETENTION = 1000  # runs kept per dataset (plus the first, which is the drift baseline)


Label = Annotated[str, Field(min_length=1, max_length=200)]
MAX_MINUTES = 525_600  # a year


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    pg_dsn: str | None = Field(None, max_length=2000)  # stored encrypted (dqm/crypt.py)
    pg_table: str | None = Field(None, max_length=300)
    row_limit: int = Field(100_000, gt=0, le=MAX_ROW_LIMIT)  # most rows read per run; bigger tables are block-sampled
    key: list[Label] | None = Field(None, max_length=20)
    ts_col: str | None = Field(None, max_length=200)
    max_age_hours: float | None = Field(None, ge=0, le=87_600, allow_inf_nan=False)  # up to ten years; NaN would silently never flag
    interval_minutes: int | None = Field(None, ge=1, le=MAX_MINUTES)  # set (with a PostgreSQL source) to schedule runs
    alert_email: str | None = Field(None, max_length=254)
    expect_every_minutes: int | None = Field(None, gt=0, le=MAX_MINUTES)  # alert if no run (hosted or runner) arrives this often
    rules: list[Rule] = Field([], max_length=100)

    @field_validator("name")
    @classmethod
    def _plain_name(cls, v):
        if any(ord(ch) < 32 for ch in v) or not v.strip():
            raise ValueError("name must be plain text on one line")
        return v.strip()

    @field_validator("alert_email")
    @classmethod
    def _single_address(cls, v):
        v = (v or "").strip()
        if v and not ONE_ADDRESS.match(v):
            raise ValueError("enter one email address")  # a list would let one confirmation unlock mail to strangers
        return v or None


def _validate(d: Dataset, has_dsn: bool):
    if d.pg_dsn:  # untrusted input: reject at save time with a clear message (it is checked again at every connect)
        try:
            safe_dsn(d.pg_dsn)
        except UnsafeSource as e:
            raise HTTPException(422, str(e))
    if bool(d.ts_col) != (d.max_age_hours is not None):  # each alone does nothing, which would look like monitoring that isn't happening
        raise HTTPException(422, "set both the timestamp column and the stale-after hours, or neither")
    if d.interval_minutes and d.interval_minutes < limits.env("DQM_MIN_INTERVAL_MINUTES", 5):
        raise HTTPException(422, f"hosted runs can be scheduled at most every {int(limits.env('DQM_MIN_INTERVAL_MINUTES', 5))} minutes")
    if d.interval_minutes and not (has_dsn and d.pg_table):
        raise HTTPException(422, "interval_minutes needs a PostgreSQL source")
    if d.expect_every_minutes and not d.alert_email:
        raise HTTPException(422, "expect_every_minutes needs alert_email")
    if bool(d.pg_table) != has_dsn:
        raise HTTPException(422, "a PostgreSQL source needs both a connection string and a table")


@app.post("/datasets", status_code=201)
def create(d: Dataset, tid: int = Depends(team)):
    _validate(d, bool(d.pg_dsn))
    with db() as c:
        cap = int(limits.env("DQM_MAX_DATASETS_PER_TEAM", 50))
        try:
            # Counting then inserting races under READ COMMITTED: two requests both see "49" and both insert. A per-team lock held until
            # commit makes the count and the insert one step for that team (and costs other teams nothing).
            with c.transaction():
                c.execute("SELECT pg_advisory_xact_lock(%s, %s)", (QUOTA_LOCK, tid))
                if c.execute("SELECT count(*) AS n FROM datasets WHERE team_id=%s", (tid,)).fetchone()["n"] >= cap:
                    made = None
                else:
                    made = c.execute("INSERT INTO datasets (team_id, name, config, next_run_at) VALUES (%s, %s, %s, CASE WHEN %s THEN now() END) RETURNING id",
                                     (tid, d.name, json.dumps(d.model_dump(exclude={"name"}) | {"pg_dsn": d.pg_dsn and crypt.encrypt(d.pg_dsn)}), bool(d.interval_minutes))).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "name exists")
        if made is None:
            raise HTTPException(403, f"your team has reached its limit of {cap} datasets; delete one, or ask your administrator to raise the limit")
        _ask_owner(c, tid, d.alert_email)
        return made


@app.get("/datasets/{ds_id}")
def get_one(ds_id: int, tid: int = Depends(team)):
    """Settings for the edit form. The connection string is never returned, only whether one is stored."""
    with db() as c:
        cfg = _owned(c, ds_id, tid)
        em = cfg.get("alert_email")
        return {**{k: v for k, v in cfg.items() if k != "pg_dsn"}, "has_dsn": bool(cfg.get("pg_dsn")),
                "alert_email_status": alerts.status(c, tid, em) if em else None}


@app.post("/datasets/{ds_id}/alert-email/confirmation")
def resend_confirmation(ds_id: int, tid: int = Depends(team)):
    """Send the opt-in email again (at most one per address per day)."""
    with db() as c:
        em = _owned(c, ds_id, tid).get("alert_email")
        if not em:
            raise HTTPException(400, "this dataset has no alert email")
        try:
            st, sent = alerts.request_confirmation(c, tid, em, send)
        except Exception:
            logging.exception("confirmation email failed")
            raise HTTPException(502, "the confirmation email could not be sent; try again later")
        return {"status": st, "sent": sent}


@app.put("/datasets/{ds_id}")
def update(ds_id: int, d: Dataset, tid: int = Depends(team)):
    """Replace settings. Omit pg_dsn to keep the stored one. History is untouched."""
    with db() as c:
        old = _owned(c, ds_id, tid)
        dsn = crypt.encrypt(d.pg_dsn) if d.pg_dsn else old.get("pg_dsn")
        if not d.pg_table:
            dsn = None  # switched to upload/runner: drop the stored credentials
        _validate(d, bool(dsn))
        try:
            c.execute("""UPDATE datasets SET name=%s, config=%s,
                         next_run_at = CASE WHEN %s THEN COALESCE(next_run_at, now()) END WHERE id=%s""",
                      (d.name, json.dumps(d.model_dump(exclude={"name"}) | {"pg_dsn": dsn}), bool(d.interval_minutes), ds_id))
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "name exists")
        _ask_owner(c, tid, d.alert_email)
        return {"id": ds_id}


def _ask_owner(c, tid: int, email: str | None):
    """New or changed alert address: send the opt-in email (no-op if already confirmed, opted out, or capped)."""
    if email:
        try:
            alerts.request_confirmation(c, tid, email, send)
        except Exception:
            logging.exception("confirmation email failed")


@app.delete("/datasets/{ds_id}", status_code=204)
def delete(ds_id: int, tid: int = Depends(team)):
    with db() as c:
        _owned(c, ds_id, tid)
        c.execute("DELETE FROM datasets WHERE id=%s", (ds_id,))  # runs cascade


@app.delete("/datasets/{ds_id}/runs", status_code=204)
def reset_history(ds_id: int, tid: int = Depends(team)):
    """Forget past runs: the next run becomes the new drift baseline and thresholds restart from scratch."""
    with db() as c:
        _owned(c, ds_id, tid)
        c.execute("DELETE FROM runs WHERE dataset_id=%s", (ds_id,))
        c.execute("UPDATE datasets SET last_error=NULL, missed_alerted_at=NULL WHERE id=%s", (ds_id,))


@app.get("/datasets")
def list_(tid: int = Depends(team)):
    with db() as c:  # config omitted: it may hold a DSN
        return c.execute("""SELECT d.id, d.name, (d.config->>'pg_table' IS NOT NULL) AS pg, r.at, r.issues, r.error, r.rows, r.sampled, (d.config->>'expect_every_minutes')::int AS expect_every_minutes,
            COALESCE(d.config->>'expect_every_minutes' IS NOT NULL AND now() - COALESCE(r.at, d.created_at) >
              (d.config->>'expect_every_minutes')::int * %s * interval '1 minute', false) AS overdue FROM datasets d LEFT JOIN LATERAL
            (SELECT at, issues, error, (profile->>'rows')::int AS rows, (profile->'source'->>'sampled')::boolean AS sampled FROM runs WHERE dataset_id=d.id ORDER BY id DESC LIMIT 1) r ON true
            WHERE d.team_id=%s ORDER BY d.id""", (GRACE, tid)).fetchall()


def _run(ds_id: int, fn, tid: int | None = None):
    """tid=None is the internal scheduler (no ownership check); API callers always pass their team."""
    with db() as c:
        row = c.execute("SELECT name, config, team_id FROM datasets WHERE id=%s AND (%s::int IS NULL OR team_id=%s)", (ds_id, tid, tid)).fetchone()
        if not row:
            raise HTTPException(404)
        cfg = row["config"] | {"name": row["name"], "team_id": row["team_id"]}
        hist = _history(c, ds_id)
        started = time.monotonic()
        try:
            prof, issues = fn(cfg, hist)
        except Exception as e:
            if isinstance(e, CheckError) and not cfg.get("pg_table"):
                raise HTTPException(422, str(e)) from e  # an upload: tell the person who sent it
            if cfg.get("pg_table"):  # hosted sources fail unattended; uploads fail in front of the user
                _source_failed(c, ds_id, cfg, e.detail if isinstance(e, HTTPException) else str(e) if isinstance(e, CheckError) else f"run failed: {type(e).__name__}")
            if isinstance(e, CheckError):
                raise HTTPException(422, str(e)) from e
            raise
        return _record(c, ds_id, cfg, prof, issues, int((time.monotonic() - started) * 1000))


def _history(c, ds_id: int) -> list[dict]:
    """Profiles a run compares against: the first (drift baseline) plus the 59 most recent. Bounded, so runs don't slow down as history grows."""
    return [r["profile"] for r in c.execute(
        """SELECT profile FROM runs WHERE dataset_id=%s AND profile IS NOT NULL
           AND (id=(SELECT min(id) FROM runs WHERE dataset_id=%s AND profile IS NOT NULL)
           OR id IN (SELECT id FROM runs WHERE dataset_id=%s AND profile IS NOT NULL ORDER BY id DESC LIMIT 59)) ORDER BY id""", (ds_id, ds_id, ds_id))]


def _strip_old_sketches(c, ds_id: int):
    """Drift only reads the newest REF_RUNS sketches, and they are most of a profile's size (a 200-column table: 217 KB each, every run
    loads 60 profiles). The run that just fell out of the window will never be read for its sketch again, so drop it."""
    row = c.execute("SELECT id FROM runs WHERE dataset_id=%s AND profile IS NOT NULL ORDER BY id DESC OFFSET %s LIMIT 1", (ds_id, REF_RUNS)).fetchone()
    if row:
        c.execute("""UPDATE runs SET profile = jsonb_set(profile, '{cols}', (SELECT coalesce(jsonb_object_agg(k, v - 'q'), '{}'::jsonb)
                     FROM jsonb_each(profile->'cols') e(k, v))) WHERE id=%s""", (row["id"],))


def _prune_runs(c, ds_id: int):
    """Keep the newest RUN_RETENTION runs and the first one (the baseline)."""
    c.execute("""DELETE FROM runs WHERE dataset_id=%s AND id <> (SELECT min(id) FROM runs WHERE dataset_id=%s)
                  AND id NOT IN (SELECT id FROM runs WHERE dataset_id=%s ORDER BY id DESC LIMIT %s)""", (ds_id, ds_id, ds_id, RUN_RETENTION))


def _source_failed(c, ds_id, cfg, reason: str):
    """Email once per distinct failure; `reason` is an error class name or our own message, never the connection string."""
    c.execute("INSERT INTO runs (dataset_id, profile, issues, error) VALUES (%s, NULL, '[]', %s)", (ds_id, reason))  # shows in history
    _prune_runs(c, ds_id)
    last = c.execute("SELECT last_error FROM datasets WHERE id=%s", (ds_id,)).fetchone()["last_error"]
    if cfg.get("alert_email") and last != reason:
        try:
            if alerts.notify(c, cfg["team_id"], cfg["alert_email"], f"[dqm] {cfg['name']}: cannot read the data source",
                             f"The check for '{cfg['name']}' did not run.\n\n{reason}\n\nYou will not be emailed again until it recovers or the error changes.", send):
                c.execute("UPDATE datasets SET last_error=%s WHERE id=%s", (reason, ds_id))
        except Exception:
            logging.exception("source-failure email failed")


def _record(c, ds_id, cfg, prof, issues, duration_ms=None):
    prev = c.execute("SELECT issues FROM runs WHERE dataset_id=%s AND profile IS NOT NULL ORDER BY id DESC LIMIT 1", (ds_id,)).fetchone()
    c.execute("UPDATE datasets SET last_error=NULL WHERE id=%s", (ds_id,))  # a good run re-arms failure alerts
    c.execute("INSERT INTO runs (dataset_id, profile, issues, duration_ms) VALUES (%s,%s,%s,%s)", (ds_id, json.dumps(prof), json.dumps(issues), duration_ms))
    _strip_old_sketches(c, ds_id)
    _prune_runs(c, ds_id)
    # alert only when the issue set changes, so a persistent problem emails once, not every run
    if issues and cfg.get("alert_email") and (not prev or prev["issues"] != issues):
        try:
            alerts.notify(c, cfg["team_id"], cfg["alert_email"], f"[dqm] {cfg['name']}: {len(issues)} issue(s)", "\n".join(issues), send)
        except Exception:
            logging.exception("alert email failed")
    return {"rows": prof["rows"], "issues": issues}


def run_pg_source(cfg, hist):
    """Hosted PostgreSQL run: read (sampled if large), then check in-process. Returns (profile, issues)."""
    df, src = _read_pg(cfg)
    return check(df, hist, cfg["key"], cfg["ts_col"], cfg["max_age_hours"], cfg.get("rules"), src)


def _read_pg(cfg):
    if not cfg["pg_dsn"] or not cfg["pg_table"]:
        raise HTTPException(400, "not a PostgreSQL dataset; use /upload")
    try:
        dsn = crypt.decrypt(cfg["pg_dsn"])
        return fetch_with_info(dsn, cfg["pg_table"], cfg["row_limit"])
    except UnsafeSource as e:
        raise HTTPException(422, str(e))
    except ValueError as e:  # undecryptable stored credentials
        raise HTTPException(500, str(e))
    except psycopg.Error as e:
        raise HTTPException(502, f"source error: {type(e).__name__}")


@app.post("/datasets/{ds_id}/run")
def run_pg(ds_id: int, tid: int = Depends(heavy)):
    return _run(ds_id, run_pg_source, tid)


@app.post("/datasets/{ds_id}/upload")
def run_upload(ds_id: int, file: UploadFile, request: Request, tid: int = Depends(heavy)):
    cap = limits.env("DQM_MAX_UPLOAD_MB", 50) * 1e6
    if int(request.headers.get("content-length") or 0) > cap + 1e6:  # +1MB multipart overhead; refuse before reading
        raise HTTPException(413, "file too large")
    parquet = (file.filename or "").endswith(".parquet")
    with tempfile.NamedTemporaryFile(suffix=".parquet" if parquet else ".csv") as t:
        size = 0
        while chunk := file.file.read(1 << 20):
            size += len(chunk)
            if size > cap:
                raise HTTPException(413, f"file too large (limit {cap / 1e6:g} MB)")
            t.write(chunk)
        t.flush()

        if parquet:  # a cheap early refusal; the real memory protection is the child process below
            try:
                import pyarrow.parquet as pq
                n = pq.ParquetFile(t.name).metadata.num_rows
            except Exception as e:
                raise HTTPException(422, f"could not read the file as Parquet: {type(e).__name__}")
            if n > limits.env("DQM_MAX_ROWS", 2_000_000):
                raise HTTPException(413, f"{n} rows exceeds the limit")
        return _run(ds_id, lambda cfg, hist: isolated.run(t.name, hist, cfg["key"], cfg["ts_col"], cfg["max_age_hours"], cfg.get("rules")), tid)


@app.get("/datasets/{ds_id}/runs")
def runs(ds_id: int, tid: int = Depends(team)):
    with db() as c:
        if not c.execute("SELECT 1 FROM datasets WHERE id=%s AND team_id=%s", (ds_id, tid)).fetchone():
            raise HTTPException(404)
        return c.execute("""SELECT id, at, issues, error, (profile->>'rows')::int AS rows,
            (profile->'source'->>'sampled')::boolean AS sampled, (profile->'source'->>'estimated_rows')::bigint AS estimated_rows,
            (SELECT max((v->>'null_rate')::float) FROM jsonb_each(profile->'cols') e(k, v)) AS max_null_rate
            FROM runs WHERE dataset_id=%s ORDER BY id DESC LIMIT 200""", (ds_id,)).fetchall()


# --- bring-your-own-runner: the customer's runner reads the data locally and sends only the profile + issues ---

Num = Annotated[float, Field(allow_inf_nan=False)]


class ColProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dtype: str = Field(max_length=100)
    null_rate: float = Field(ge=0, le=1, allow_inf_nan=False)
    q: list[Num] | None = Field(None, max_length=50)  # quantile sketch of a numeric column


class SourceInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sampled: bool
    estimated_rows: int | None = Field(None, ge=0, le=2**62)


class Profile(BaseModel):
    """Exactly what dqm.core.profile() produces. Runners are untrusted, and these values are later cast to numbers in SQL and fed to
    the checks, so one malformed profile must not be able to break every page and run that reads it."""
    model_config = ConfigDict(extra="forbid")
    rows: int = Field(ge=0, le=2**31 - 1)
    dup_rate: float = Field(ge=0, le=1, allow_inf_nan=False)
    cols: dict[Annotated[str, Field(max_length=200)], ColProfile]
    source: SourceInfo | None = None

    @field_validator("cols")
    @classmethod
    def _not_too_wide(cls, v):
        if len(v) > MAX_COLUMNS:
            raise ValueError(f"more than {MAX_COLUMNS} columns")
        return v


class Result(BaseModel):
    profile: Profile
    issues: list[Annotated[str, Field(max_length=500)]] = Field(max_length=500)  # a runner is untrusted too: bound what it can store and what we email


def _owned(c, ds_id, tid):
    row = c.execute("SELECT name, config FROM datasets WHERE id=%s AND team_id=%s", (ds_id, tid)).fetchone()
    if not row:
        raise HTTPException(404)
    return row["config"] | {"name": row["name"], "team_id": tid}


@app.get("/datasets/{ds_id}/spec")
def spec(ds_id: int, tid: int = Depends(team)):
    """What a runner needs: check settings + past profiles (summary stats). Never the source credentials."""
    with db() as c:
        cfg = _owned(c, ds_id, tid)
        profiles = _history(c, ds_id)
        return {**{k: cfg.get(k) for k in ("key", "ts_col", "max_age_hours", "rules")}, "profiles": profiles}


@app.post("/datasets/{ds_id}/results")
def results(ds_id: int, r: Result, tid: int = Depends(team)):
    with db() as c:
        return _record(c, ds_id, _owned(c, ds_id, tid), r.profile.model_dump(exclude_none=True), r.issues)


@app.get("/datasets/{ds_id}/cost")
def cost(ds_id: int, row_limit: int | None = Query(None, gt=0, le=MAX_ROW_LIMIT), tid: int = Depends(team)):
    """What a run would cost at `row_limit` (default: the dataset's) and for a full check. Plans only, reads no rows.
    Time is extrapolated linearly from this dataset's latest successful run, so it is an estimate, not a promise."""
    with db() as c:
        cfg = _owned(c, ds_id, tid)
        if not cfg.get("pg_dsn") or not cfg.get("pg_table"):
            raise HTTPException(400, "cost estimates are for PostgreSQL datasets")
        last = c.execute("""SELECT (profile->>'rows')::int AS rows, duration_ms FROM runs WHERE dataset_id=%s AND profile IS NOT NULL
                            AND duration_ms IS NOT NULL AND (profile->>'rows')::int > 0 ORDER BY id DESC LIMIT 1""", (ds_id,)).fetchone()
    try:
        est = estimate(crypt.decrypt(cfg["pg_dsn"]), cfg["pg_table"])
    except UnsafeSource as e:
        raise HTTPException(422, str(e))
    except ValueError as e:  # undecryptable stored credentials
        raise HTTPException(500, str(e))
    except psycopg.Error as e:
        raise HTTPException(502, f"source error: {type(e).__name__}")
    limit = row_limit or cfg.get("row_limit") or 100_000
    per_row = last["duration_ms"] / 1000 / last["rows"] if last else None  # seconds per row, read + check

    def scenario(rows: int) -> dict:
        secs = rows * per_row if per_row is not None else None
        return {"rows": rows, "bytes": rows * est["row_width"], "seconds": secs, "over_timeout": secs is not None and secs > DEFAULT_TIMEOUT_S}
    n = est["estimated_rows"]
    return {**est, "limit": limit, "sampled": n > limit, "at_limit": scenario(min(n, limit)),
            "full": {**scenario(n), "fits_row_limit": n <= MAX_ROW_LIMIT}, "timeout_seconds": DEFAULT_TIMEOUT_S,
            "based_on": last and {"rows": last["rows"], "seconds": last["duration_ms"] / 1000}}


# --- public: the person who owns an address, not a signed-in team, calls these from the links in our emails ---

class Token(BaseModel):
    token: str = Field(max_length=2000)


def _public_guard(request: Request):
    ip = client_ip(request)
    if ip and (retry := limits.hit(f"public:{ip}", limits.env("DQM_PUBLIC_PER_MIN", 30))):
        raise _too_many(retry)


@app.post("/alerts/confirm")
def alerts_confirm(t: Token, request: Request):
    _public_guard(request)
    with db() as c:
        email = alerts.confirm(c, t.token)
    if not email:
        raise HTTPException(400, "this link is invalid or has expired")
    return {"email": email}


@app.post("/alerts/unsubscribe")
def alerts_unsubscribe(t: Token, request: Request):
    _public_guard(request)
    with db() as c:
        email = alerts.unsubscribe(c, t.token)
    if not email:
        raise HTTPException(400, "this link is invalid")
    return {"email": email}


def serve():
    """`dqm-api`: start the API (the desktop app uses this; from a clone you can also run `uvicorn dqm.api:app`)."""
    import argparse
    import uvicorn
    a = argparse.ArgumentParser(prog="dqm-api", description="Run the Data Quality Monitor API. Settings come from the environment or a .env file in the current folder.")
    a.add_argument("--host", default="127.0.0.1"); a.add_argument("--port", type=int, default=8000)
    o = a.parse_args()
    uvicorn.run(app, host=o.host, port=o.port)
