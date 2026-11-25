# Data Quality Monitor

<!-- badges:start -->
[![License](https://img.shields.io/badge/license-MIT-green)](https://github.com/AWeebTaku/Data-Quality-Monitor/blob/main/LICENSE) ![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![Next.js](https://img.shields.io/badge/Next.js-000000?logo=nextdotjs&logoColor=white)
<!-- badges:end -->

Checks datasets that arrive again and again (daily exports, nightly loads, a table that changes) and tells you when something
looks wrong: missing values, duplicate records, a column that changed type, data that stopped arriving, a sudden drop in rows, a
shifted distribution, or values that break your own rules. It is built for small analytics teams that do not need an enterprise
observability suite.

It can run in two ways, and they share the same checks:

- **As a command-line tool** (`dqm`) on your own machine, a server, or in CI. Your data never leaves. Nothing to host.
- **As a hosted service** with a web dashboard, schedules, history charts and email alerts. It reads a PostgreSQL table or an
  uploaded file, or it receives only the summary from a runner you operate yourself.

What it never does: modify your data. Every read is read-only, and the only thing it writes about a dataset is a small summary
(row count, null rates, a sketch of each numeric column's shape), never the rows themselves.

## Contents

- [What it checks](#what-it-checks)
- [How it fits together](#how-it-fits-together)
- [Option 1: the command-line tool](#option-1-the-command-line-tool) (any operating system, about 5 minutes)
- [Option 2: the full service on your machine](#option-2-the-full-service-on-your-machine) (Linux, macOS, Windows)
- [Option 3: bring your own runner](#option-3-bring-your-own-runner)
- [Configuration reference](#configuration-reference)
- [How well does it detect problems?](#how-well-does-it-detect-problems)
- [Privacy and security](#privacy-and-security)
- [Developing and testing](#developing-and-testing)
- [Project layout](#project-layout) and [Known limits](#known-limits)

## What it checks

| Check | It flags when | Needs history? |
|---|---|---|
| **Missing values** | a column's share of empty values jumps above its usual range | yes |
| **Duplicates** | the share of duplicate records rises (by your key columns, or whole rows) | yes |
| **Schema** | a column was added, removed, or changed type | yes |
| **Volume** | the row count is far outside its usual range | yes |
| **Drift** | a numeric column's distribution moved compared with the last 14 runs | yes |
| **Freshness** | the newest timestamp is older than you allow | no |
| **Value rules** | values break a rule you wrote: `min`, `max`, an `allowed` list, or a `regex` | no |

"Its usual range" is learned from the runs so far, so thresholds adapt as history builds. A new dataset starts with fixed,
conservative thresholds and switches to adaptive ones after 5 runs.

## How it fits together

```
 your data (CSV, Parquet, PostgreSQL)
        |
        v
 +-------------+      summary + issues       +--------------------------------------+
 |  dqm CLI    | --------------------------> |  hosted service (optional)           |
 | (anywhere)  |   (never the rows)          |  API  +  worker  +  dashboard        |
 +-------------+                             |  PostgreSQL: settings and history    |
                                             +--------------------------------------+
```

| Part | What it is |
|---|---|
| `dqm` (CLI) | The checker. Reads a file or table, prints issues, remembers history in a small JSON file. |
| API (`dqm.api`) | FastAPI service: datasets, runs, uploads, runner endpoints. Teams sign in with an API key. |
| Worker (`dqm-worker`) | Runs scheduled PostgreSQL checks and sends the "no run received" alerts. |
| Dashboard (`web/`) | Next.js site: dataset list, charts, forms, history. Talks to the API on the server side. |
| PostgreSQL | Stores dataset settings and run history for the service. (Not needed for the CLI.) |

## Option 1: the command-line tool

You need **Python 3.11 or newer**. This installs only polars, numpy and pyarrow, no web stack.

### 1. Install Python and pipx

| System | Commands |
|---|---|
| **Ubuntu / Debian** | `sudo apt update && sudo apt install -y python3 python3-venv pipx git` then `pipx ensurepath` |
| **Fedora** | `sudo dnf install -y python3 pipx git` then `pipx ensurepath` |
| **Arch** | `sudo pacman -S python python-pipx git` then `pipx ensurepath` |
| **macOS** (Homebrew) | `brew install python@3.12 pipx git` then `pipx ensurepath` |
| **Windows** (PowerShell) | `winget install Python.Python.3.12 Git.Git`, close and reopen PowerShell, then `py -m pip install --user pipx` and `py -m pipx ensurepath` |

Open a new terminal afterwards so the PATH change takes effect. Check with `python3 --version` (on Windows: `py --version`).

### 2. Install the tool

It is not on PyPI yet, so install it from a clone of this repository:

```bash
git clone https://github.com/AWeebTaku/Data-Quality-Monitor.git
cd Data-Quality-Monitor
pipx install .                 # to also read PostgreSQL tables:  pipx install ".[pg]"
dqm --help
```

### 3. Run it

```bash
dqm data.csv --key id --ts-col updated_at --max-age-hours 24 --rules rules.json
```

| Option | Meaning |
|---|---|
| `--key id` | column(s) that identify one record; used to count duplicates (default: whole rows) |
| `--ts-col updated_at --max-age-hours 24` | freshness check: complain if the newest timestamp is older than 24 hours. Give both or neither. |
| `--rules rules.json` | your value rules (below) |
| `--pg-table schema.table` | read a PostgreSQL table instead of a file; connection string in the `DQM_PG_DSN` environment variable |
| `--state path.json` | where history is kept (default `dqm_state.json` in the current folder) |
| `--json` | print issues as JSON |

A rules file:

```json
[
  {"col": "fare_amount", "min": 0, "max": 500},
  {"col": "status", "allowed": ["open", "closed"]},
  {"col": "zip", "regex": "^\\d{5}$", "max_rate": 0.01}
]
```

Each rule needs at least one of `min`, `max`, `allowed`, `regex`. `max_rate` (0 to 1, default 0) is the share of violations you
tolerate. Dates are ISO strings such as `"2024-06-30"`. Empty values are left to the missing-values check.

**History.** Run it on every new delivery. History lives in `dqm_state.json` (the only file it writes; replaced atomically,
trimmed to the 60 latest runs, and set aside as `.corrupt` if it is ever unreadable).

**Exit codes** (for cron and CI): `0` checks passed, `1` issues found, `2` the tool could not run (one line on stderr; set
`DQM_DEBUG=1` to see the traceback).

Try it in 30 seconds:

```bash
printf 'id,amount\n1,10\n2,-5\n2,40\n' > data.csv
echo '[{"col": "amount", "min": 0}]' > rules.json
dqm data.csv --key id --rules rules.json      # prints a "below min 0" issue and exits 1
```

## Option 2: the full service on your machine

This runs the API, the worker and the dashboard, backed by PostgreSQL. You need four things installed:
**Python 3.11+**, **uv** (Python package manager), **Node.js 20+** (with npm), and **PostgreSQL 13+**.

> **Which operating system?** Linux is the tested platform and the one to use in production. macOS works the same way.
> **Windows:** the command-line tool works natively, but for the service we recommend [WSL2](https://learn.microsoft.com/windows/wsl/install)
> (install Ubuntu, then follow the Ubuntu column). The service has not been tried natively on Windows, and one safety feature
> (the memory ceiling for uploaded files) is Linux-only.

### 1. Install the prerequisites

**Ubuntu / Debian**

```bash
sudo apt update
sudo apt install -y python3 python3-venv git curl postgresql
curl -LsSf https://astral.sh/uv/install.sh | sh        # installs uv; open a new terminal afterwards
node --version                                         # must print v20 or newer; if not, install Node 20+ from https://nodejs.org
```

If `node` is missing or too old: `sudo apt install -y nodejs npm` may install an old version; prefer the installer or nvm from
[nodejs.org](https://nodejs.org/en/download).

**Fedora**

```bash
sudo dnf install -y python3 git curl nodejs npm postgresql-server
sudo postgresql-setup --initdb && sudo systemctl enable --now postgresql
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Fedora's default PostgreSQL rejects password logins over `localhost` (`ident`). In `/var/lib/pgsql/data/pg_hba.conf` change the
`ident` entries for `127.0.0.1/32` and `::1/128` to `scram-sha-256`, then `sudo systemctl restart postgresql`.

**Arch**

```bash
sudo pacman -S python git nodejs npm postgresql uv
sudo -iu postgres initdb -D /var/lib/postgres/data
sudo systemctl enable --now postgresql
```

**macOS** (with [Homebrew](https://brew.sh))

```bash
brew install python@3.12 node postgresql@16 uv git
brew services start postgresql@16
```

**Windows**: use WSL2 with Ubuntu as above. If you want to try native Windows anyway (PowerShell):

```powershell
winget install Python.Python.3.12 OpenJS.NodeJS.LTS PostgreSQL.PostgreSQL.16 astral-sh.uv Git.Git
```

Close and reopen PowerShell afterwards. The PostgreSQL installer asks for a password for the `postgres` user; remember it.

### 2. Get the code and install it

```bash
git clone https://github.com/AWeebTaku/Data-Quality-Monitor.git
cd Data-Quality-Monitor
uv sync                       # creates .venv and installs everything the service and tests need
cd web && npm install && cd ..
```

### 3. Create the database

| System | Commands |
|---|---|
| **Linux** | `sudo -u postgres psql -c "CREATE USER dqm WITH PASSWORD 'change-me';" -c "CREATE DATABASE dqm OWNER dqm;"` |
| **macOS** | `createdb dqm` |
| **Windows** (native) | `psql -U postgres -c "CREATE USER dqm WITH PASSWORD 'change-me';" -c "CREATE DATABASE dqm OWNER dqm;"` (if `psql` is not found, use the full path, e.g. `& "C:\Program Files\PostgreSQL\16\bin\psql.exe"`) |

Your connection string is then `postgresql://dqm:change-me@localhost:5432/dqm` (macOS: `postgresql://localhost/dqm`).
Change `change-me` to a real password. The service creates its own tables on first start.

### 4. Set the environment

The three programs read their settings from environment variables, so set these in **every terminal** you start one from.

First generate a secret key. It encrypts the PostgreSQL connection strings teams store, so **keep a copy**: without it those
strings cannot be read back.

```bash
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

| | macOS / Linux (bash, zsh) | Windows (PowerShell) |
|---|---|---|
| Database | `export DQM_DB_DSN="postgresql://dqm:change-me@localhost:5432/dqm"` | `$env:DQM_DB_DSN = "postgresql://dqm:change-me@localhost:5432/dqm"` |
| Secret key | `export DQM_SECRET_KEY="<the key you generated>"` | `$env:DQM_SECRET_KEY = "<the key you generated>"` |
| Dashboard address | `export DQM_PUBLIC_URL="http://localhost:3000"` | `$env:DQM_PUBLIC_URL = "http://localhost:3000"` |
| Local databases | `export DQM_ALLOW_PRIVATE_SOURCES=1` | `$env:DQM_ALLOW_PRIVATE_SOURCES = "1"` |

`DQM_PUBLIC_URL` is used in the links inside confirmation emails; the API refuses to start without it (or without
`DQM_ALERT_VERIFICATION=off`, for a single-team install). `DQM_ALLOW_PRIVATE_SOURCES=1` lets a dataset point at a database on
`localhost` or your own network; leave it unset on a public, multi-team service (see [Privacy and security](#privacy-and-security)).

### 5. Start everything (three terminals, from the project folder)

```bash
# terminal 1: the API on http://localhost:8000  (interactive docs at /docs)
uv run uvicorn dqm.api:app --port 8000

# terminal 2: the worker (scheduled runs and "no run received" alerts)
uv run dqm-worker

# terminal 3: the dashboard on http://localhost:3000
cd web
npm run build && npm start        # or `npm run dev` while developing
```

Port 8000 busy? Use another (`--port 8001`) and tell the dashboard: `export DQM_API=http://localhost:8001` (PowerShell:
`$env:DQM_API = "http://localhost:8001"`) before starting it.

### 6. Create your team and sign in

```bash
uv run dqm-admin create-team "My team"      # prints an API key once: save it
```

Open <http://localhost:3000>, paste the key, and choose **New dataset**. Other admin commands: `rotate-key NAME`,
`delete-team NAME`, `list-teams`.

### 7. Add a dataset

In the dashboard choose one of three ways to feed it:

1. **Upload a file** (CSV or Parquet) on the dataset page. Quickest way to try things.
2. **PostgreSQL table.** Give a connection string (use a read-only database user) and a table. The service reads at most
   100,000 rows per run, in a read-only session with a 30 second timeout. Larger tables are block-sampled so rows come from across
   the whole table; sampled runs are labelled in the dashboard. Set "Run every" for a schedule (at least 5 minutes) and add an
   alert email. The first time an address is used, it gets one email asking to confirm; nothing else is sent until it does.
3. **Your own runner**, so data never leaves your network (next section).

Email needs a mail server: set `DQM_SMTP_HOST`, `DQM_SMTP_PORT` (default 587), and if it needs a login `DQM_SMTP_USER`,
`DQM_SMTP_PASS`, plus `DQM_SMTP_FROM`. To try everything without email, set `DQM_ALERT_VERIFICATION=off`.

### If something goes wrong

| Symptom | Likely cause and fix |
|---|---|
| `DQM_SECRET_KEY is not set` | Set the variable in the terminal that starts the API (and worker). |
| `set DQM_PUBLIC_URL ... or DQM_ALERT_VERIFICATION=off` | Set one of the two (step 4). |
| `password authentication failed` / `connection refused` | PostgreSQL is not running, or the password or port in `DQM_DB_DSN` is wrong. Test with `psql "$DQM_DB_DSN"`. |
| Dashboard says it could not load or reach the service | The API is not running, or `DQM_API` points at the wrong port. |
| "private or local address" when adding a PostgreSQL source | Set `DQM_ALLOW_PRIVATE_SOURCES=1` on the API for local databases. |
| `npm run build` fails fetching fonts | The build downloads the Geist font once; it needs internet access. |
| "Address already in use" | Another program has the port; pick another and update `DQM_API` / the URL you open. |
| Dashboard shows an old state after changing env vars | Restart the process; environment variables are read at start. |

## Option 3: bring your own runner

For teams that cannot hand over data or credentials. In the dashboard create a dataset **without** a source, then on a machine you
control (install the CLI as in Option 1, with `[pg]` if you read PostgreSQL):

```bash
export DQM_API_KEY=<team key>
export DQM_PG_DSN=postgresql://readonly@host/db          # stays on your machine
dqm --pg-table public.orders --server https://dqm.example.com --dataset 7
# or a file:  dqm orders.parquet --server https://dqm.example.com --dataset 7
```

The runner downloads the dataset's settings and recent summaries, runs every check locally, and uploads only the result.
Schedule it with cron, Task Scheduler or your orchestrator, and set "Expect a run at least every N minutes" on the dataset so
you are emailed if it goes quiet. `--dry-run` prints exactly what would be sent and sends nothing.

**What leaves your environment:** column names and types, row count, duplicate rate, each column's share of empty values, for
numeric columns a 50-point sketch of the distribution (never the minimum or maximum), whether the read was a sample and the
table's estimated size, and the issue messages (column names, counts, percentages). **What does not:** cell values, text
contents, and your database connection string. Column names can themselves be sensitive; on a very small table a sketch value
can coincide with a real value.

## Configuration reference

All settings are environment variables. Defaults in brackets.

**Required for the service**

| Variable | Meaning |
|---|---|
| `DQM_DB_DSN` | PostgreSQL connection string for the service's own data |
| `DQM_SECRET_KEY` | Fernet key(s) that encrypt stored connection strings. Several, comma separated, to rotate: new key first |
| `DQM_PUBLIC_URL` | the dashboard's address, used in email links (or set `DQM_ALERT_VERIFICATION=off`) |

**Service behaviour**

| Variable | Meaning |
|---|---|
| `DQM_ALLOW_PRIVATE_SOURCES` | `1` lets PostgreSQL sources be on private or local addresses (self-hosted only) |
| `DQM_ALERT_VERIFICATION` | `off` skips the email opt-in (single-team installs) [on] |
| `DQM_SMTP_HOST` / `_PORT` / `_USER` / `_PASS` / `_FROM` / `_TIMEOUT` | outgoing mail [localhost / 587 / none / none / dqm@localhost / 10 s] |
| `DQM_TRUST_FORWARDED` | `1` when the API is reachable only through a proxy or the dashboard: use the last `X-Forwarded-For` entry as the client address |
| `DQM_ISOLATE_UPLOADS` | `0` analyzes uploads in-process instead of a child process [on] |
| `DQM_API` | (dashboard) the API's address [http://localhost:8000] |
| `DQM_API_TIMEOUT_MS` | (dashboard) wait for the API before giving up [15000; uploads 120000] |

**Quotas and limits**

| Variable | Meaning [default] |
|---|---|
| `DQM_MAX_DATASETS_PER_TEAM` | datasets per team [50] |
| `DQM_MIN_INTERVAL_MINUTES` | shortest schedule for a hosted run [5] |
| `DQM_MAX_UPLOAD_MB` / `DQM_MAX_ROWS` | upload size [50] / rows in a Parquet upload [2,000,000] |
| `DQM_MAX_JSON_KB` | largest JSON request body [4096] |
| `DQM_MAX_READ_MB` | memory budget for one PostgreSQL read [1000] |
| `DQM_CHILD_MEM_MB` / `DQM_CHILD_CPU_S` | memory and CPU ceiling for analyzing an upload, Linux only [1024 / 60] |
| `DQM_RATE_PER_MIN` / `DQM_HEAVY_PER_MIN` | requests per team per minute [120] / runs and uploads per team per minute [10] |
| `DQM_AUTH_FAIL_PER_MIN` / `DQM_PUBLIC_PER_MIN` | wrong keys per client per minute before lockout [20] / public email-link calls per minute [30] |
| `DQM_ALERTS_PER_DAY` / `DQM_CONFIRMS_PER_DAY` | alert emails per team per day [200] / confirmation emails per team per day [10] |

**Command-line tool:** `DQM_PG_DSN` (database to read), `DQM_API_KEY` (runner mode), `DQM_DEBUG=1` (show tracebacks).

Over a limit the API answers 413 or 429 with `Retry-After`. Rate-limit counters are per API process.

## How well does it detect problems?

Tested by injecting known problems into generated data and measuring what is caught (200 random seeds per setting, 12 prior
runs; full tables and the method in [`eval/RESULTS.md`](eval/RESULTS.md)):

| Problem injected | Caught |
|---|---|
| a column changes type, or is dropped | 100% |
| mean shifts by 0.25 standard deviations (0.1 sd) | 100% (0.1 sd: 0%) |
| spread grows by 20% (50%) | 86% (100%) |
| 5 extra points of empty values (2 points) | 100% (44%) |
| 1% duplicate rows (0.5%) | 100% (0%) |
| row count falls 60% (30%) | 100% (28%) |

False alarms on clean data: about 4% in a dataset's first week (5 runs of history), about 0% from 12 runs on. Run
`uv run python eval/run_eval.py` to reproduce, and `uv run python eval/longrun.py` for how drift behaves over 120 runs: it follows
slow growth and weekly rhythms instead of alarming forever, and still flags a real level change on every run of its first week.

This is generated data, so treat the numbers as a guide to relative strengths and weaknesses, and recheck thresholds on yours.

## Privacy and security

- **Read-only.** Source databases are read in a read-only session; uploaded files are analyzed and discarded.
- **Encrypted credentials.** Stored PostgreSQL connection strings are encrypted with `DQM_SECRET_KEY` and never returned by the API.
- **Teams are isolated.** Every request needs a team API key; another team's data returns 404. Keys are shown once and stored hashed.
- **Hosted sources are restricted.** A connection string may only use plain options, and its host must resolve to public addresses
  (no loopback, private ranges, cloud metadata, or unix sockets); the checked address is the one connected to, and the rule is
  re-applied at every run. `DQM_ALLOW_PRIVATE_SOURCES=1` relaxes the address rule for self-hosting.
- **Uploads are sandboxed.** Files are analyzed in a child process with no secrets and, on Linux, a memory and CPU ceiling, so a
  hostile file kills only the child.
- **Email is opt-in.** An address gets nothing until its owner confirms, every email has a stop-all link, and there are daily caps.
- **Bounded inputs.** Request bodies, uploads, rules, columns and runner results all have size limits and are validated.
- Run the dashboard behind HTTPS in production; the sign-in cookie is marked secure there.

## Developing and testing

```bash
uv sync                              # installs the app and the test tools
uv run pytest                        # API tests; they start a throwaway PostgreSQL themselves (no setup)
cd web && npm run build              # type-checks and builds the dashboard
```

Browser tests (headless Chrome through Playwright) live in `e2e/`. Install once with `cd e2e && npm install`, build the dashboard,
then from the project root run `uv run python e2e/stack.py` (full flow), `uv run python e2e/stack.py a11y.mjs` (accessibility scan),
or `uv run python e2e/stall.py` (dashboard against a stalled API). They need Chrome: set `CHROME` to its path if it is not at
`/usr/bin/google-chrome-stable` (macOS: `/Applications/Google Chrome.app/Contents/MacOS/Google Chrome`).

The test suite and the browser tests have been run on Linux. The ceiling-related tests are skipped on other systems.

**API.** Interactive docs at `/docs`. Every endpoint needs `Authorization: Bearer <team key>`:

| | |
|---|---|
| `POST /datasets`, `GET /datasets` | create / list with latest status |
| `GET`, `PUT`, `DELETE /datasets/{id}` | read settings (never the connection string) / replace / delete with its runs |
| `POST /datasets/{id}/run`, `POST /datasets/{id}/upload` | run a PostgreSQL dataset now / check an uploaded file |
| `GET`, `DELETE /datasets/{id}/runs` | history / reset history (thresholds and drift reference start over) |
| `GET /datasets/{id}/cost?row_limit=N` | plan a read without running it: size, bytes, estimated time |
| `GET /datasets/{id}/spec`, `POST /datasets/{id}/results` | used by runners |

## Project layout

```
dqm/          the Python package
  core.py       the checks (profile, drift, volume, rules, freshness)
  cli.py        the `dqm` command
  api.py        the FastAPI service
  worker.py     scheduler and missed-run alerts
  pg.py         read-only PostgreSQL reader, sampling, address policy
  isolated.py   sandbox for analyzing uploaded files
  alerts.py     email opt-in, opt-out and caps
  admin.py      `dqm-admin` team and key management
web/          the Next.js dashboard
tests/        API and CLI tests (pytest)
e2e/          browser tests (Playwright) and a fake mail server
eval/         detection-quality evaluation and long-run simulation
BRIEF.md      the original project brief
```

## Known limits

- **Slow trends are not flagged.** Drift is measured against the last 14 runs, so a sudden change is flagged for about a week and then
  becomes the new normal. To be told about slow movement, add a `min`/`max` rule on the column.
- **Numeric columns only** get drift detection. Text and category columns get missing, duplicate and schema checks.
- **Hard to catch:** shifts under about 0.25 standard deviations, duplicates under 1%, empty-value increases under 2 points, and row
  count changes under about 30%.
- **PostgreSQL only** as a database source (CSV and Parquet files work everywhere).
- **Sampled tables:** for tables larger than the row limit the service reads a block sample, so duplicates are undercounted and the
  row-count check is off; the dashboard says so on those datasets.
- **One run** reads at most 2,000 columns and 100,000 rows by default (1,000,000 maximum); each dataset keeps its newest 1,000 runs.
- **Worker is a single loop.** One slow database delays others in the same pass; run a second worker if that matters (they never
  pick the same dataset twice). The "no run received" alert lives in the worker: if the worker is down, nothing sends it.
- **Admin is command-line only:** no self-service signup, one key per team, and lifting an email opt-out means deleting the row from
  the `email_suppressed` table.
- **Not tested** behind a reverse proxy (the dashboard needs the original `Host` / `X-Forwarded-Host` passed through), on native
  Windows, or in Firefox and Safari.
- **Not published** to PyPI yet; install from a clone.

## License

[MIT](LICENSE)
