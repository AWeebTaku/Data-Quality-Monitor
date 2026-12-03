# Data Quality Monitor

<!-- badges:start -->
[![CI](https://github.com/AWeebTaku/Data-Quality-Monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/AWeebTaku/Data-Quality-Monitor/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/AWeebTaku/Data-Quality-Monitor?include_prereleases&label=release)](https://github.com/AWeebTaku/Data-Quality-Monitor/releases)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Website](https://img.shields.io/badge/website-GitHub%20Pages-0d6471)](https://aweebtaku.github.io/Data-Quality-Monitor/)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![Next.js](https://img.shields.io/badge/Next.js-000000?logo=nextdotjs&logoColor=white) ![Tauri](https://img.shields.io/badge/Tauri-24C8DB?logo=tauri&logoColor=white) ![Rust](https://img.shields.io/badge/Rust-000000?logo=rust&logoColor=white) ![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB) ![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white) ![Vite](https://img.shields.io/badge/Vite-646CFF?logo=vite&logoColor=white) ![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-06B6D4?logo=tailwindcss&logoColor=white) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
<!-- badges:end -->

Checks datasets that arrive again and again (daily exports, nightly loads, a table that changes) and tells you when something
looks wrong: missing values, duplicate records, a changed column type, data that stopped arriving, a drop in rows, a shifted
distribution, or values that break your own rules. Built for small analytics teams. It never modifies your data: reads are
read-only, and only a small summary is stored (row count, null rates, a sketch of each numeric column), never the rows.

[Website](https://aweebtaku.github.io/Data-Quality-Monitor/) · [Download](https://github.com/AWeebTaku/Data-Quality-Monitor/releases/latest) · [Evaluation](eval/RESULTS.md)

## What it checks

| Check | It flags when | Needs history? |
|---|---|---|
| **Missing values** | a column's share of empty values jumps above its usual range | yes |
| **Duplicates** | the share of duplicate records rises (by your key columns, or whole rows) | yes |
| **Schema** | a column was added, removed, or changed type | yes |
| **Volume** | the row count is far outside its usual range | yes |
| **Drift** | a numeric column's distribution moved compared with the last 14 runs | yes |
| **Freshness** | the newest timestamp is older than you allow | no |
| **Value rules** | values break a `min`, `max`, `allowed` list or `regex` you wrote | no |

Thresholds are learned from past runs: a new dataset starts with fixed, conservative limits and switches to adaptive ones after 5 runs.

## Two ways to use it

| | **Desktop app (GUI)** | **Command line (CLI)** |
|---|---|---|
| What | One installable program that sets everything up and manages datasets | A clone of this repo, driven by commands |
| Interface | The app's window, plus an optional read-only web page you can share | `dqm` in a terminal; the full service adds a web dashboard |
| Setup | [Desktop app](#desktop-app) | [Command line](#command-line) |

```
 your data (CSV, Parquet, PostgreSQL)
        |
        v
  +-----------+   summary + issues (never rows)   +-------------------------------+
  | dqm  CLI  | --------------------------------> | service: API + worker         |
  | (anywhere)|                                   | PostgreSQL: settings, history |
  +-----------+                                   | web dashboard (CLI route)     |
                                                  +-------------------------------+
                 desktop app: installs, sets up, starts and manages the service
```

## Desktop app

**1. Install it.** Download the build for your system from the [latest release](https://github.com/AWeebTaku/Data-Quality-Monitor/releases/latest):

| System | File | Install |
|---|---|---|
| Windows | `.msi` or `.exe` | run it |
| macOS | `.dmg` (Apple silicon and Intel) | drag to Applications |
| Debian, Ubuntu | `.deb` | `sudo apt install ./*.deb` |
| Fedora, RHEL | `.rpm` | `sudo dnf install ./*.rpm` |
| Arch | `.pkg.tar.zst` | `sudo pacman -U ./*.pkg.tar.zst` |
| Any Linux | `.AppImage` | `chmod +x *.AppImage && ./*.AppImage` |

The app is a [Tauri](https://tauri.app) shell (Rust) around a React and TypeScript interface. To build it yourself, install
[Node.js 20+](https://nodejs.org), [Rust](https://rustup.rs) and the [Tauri prerequisites](https://v2.tauri.app/start/prerequisites/), then:

```bash
cd desktop && npm install
npm run tauri dev      # run with hot reload
npm run tauri build    # make the installers for your system (src-tauri/target/release/bundle)
```

**2. Follow the Overview page.** It lists every setup step and opens the next one. Each page keeps its settings, its buttons and
its own **Output** panel together:

| Page | Does |
|---|---|
| **Requirements** | checks uv, git and PostgreSQL for your system; Install buttons show the exact command first, and ask for your password through the system prompt when needed |
| **Install** | downloads the programs with uv: **everything**, or **the command-line tool only** (hides the service pages) |
| **Database** | creates the PostgreSQL database and user (Linux and macOS use the PostgreSQL system account, no admin password) and tests the connection |
| **Settings** | secret key, ports and two switches, saved to a private `.env`. **Back up the secret key.** |
| **Team and key** | creates your team and shows its API key once; the app remembers it |
| **Service** | starts and stops the service and scheduler; shares the read-only web view |
| **Datasets** | create, edit and delete datasets, run a check, check a file, read run history and issues |
| **Command line** | the built-in `dqm --help` |
| **Bring your own runner** | set up, preview, run and schedule a runner (see [section C](#c-bring-your-own-runner)) |

**3. Share results (optional).** On the **Service** page, start the *web view*: a page that only displays datasets and their runs.
Pick a port and an access code, and tick "Let other computers on my network open it" to share it. It is read-only (every other
request is refused) but plain HTTP behind one access code, so use it on a trusted network only.

Settings, saved runner setups and the remembered key live in your user config folder (`~/.config/dqm-desktop` on Linux), readable
only by you. Run from a clone, the app uses the clone's `.env` and `uv run` instead, so both ways share one set of settings.

## Command line

You need **Python 3.11+**. For the service you also need **uv**, **Node.js 20+** and **PostgreSQL 13+**.

| System | Install the prerequisites |
|---|---|
| Ubuntu, Debian | `sudo apt install -y python3 python3-venv git curl postgresql` then `curl -LsSf https://astral.sh/uv/install.sh \| sh`; Node 20+ from [nodejs.org](https://nodejs.org/en/download) |
| Fedora | `sudo dnf install -y python3 git curl nodejs npm postgresql-server`, `sudo postgresql-setup --initdb && sudo systemctl enable --now postgresql`, then uv as above |
| Arch | `sudo pacman -S python git nodejs npm postgresql uv`, `sudo -iu postgres initdb -D /var/lib/postgres/data`, `sudo systemctl enable --now postgresql` |
| macOS | `brew install python@3.12 node postgresql@16 uv git && brew services start postgresql@16` |
| Windows | the CLI works natively; for the service use [WSL2](https://learn.microsoft.com/windows/wsl/install) with Ubuntu |

### A. The `dqm` tool only

```bash
git clone https://github.com/AWeebTaku/Data-Quality-Monitor.git && cd Data-Quality-Monitor
pipx install .                 # add PostgreSQL reading with:  pipx install ".[pg]"
dqm --help
dqm data.csv --key id --ts-col updated_at --max-age-hours 24 --rules rules.json
```

| Option | Meaning |
|---|---|
| `--key id` | column(s) identifying one record, to count duplicates (default: whole rows) |
| `--ts-col C --max-age-hours N` | freshness check; give both or neither |
| `--rules rules.json` | value rules (below) |
| `--pg-table schema.table` | read a PostgreSQL table; connection string in `DQM_PG_DSN` |
| `--state path.json` | history file (default `dqm_state.json`, the only file it writes) |
| `--json` | print issues as JSON |

Rules file: each rule needs one of `min`, `max`, `allowed`, `regex`; `max_rate` (0 to 1, default 0) is the tolerated share of violations.

```json
[{"col": "fare_amount", "min": 0, "max": 500}, {"col": "status", "allowed": ["open", "closed"]}, {"col": "zip", "regex": "^\\d{5}$", "max_rate": 0.01}]
```

Exit codes for cron and CI: `0` passed, `1` issues found, `2` the tool could not run (`DQM_DEBUG=1` shows the traceback).

### B. The full service and its web dashboard

```bash
git clone https://github.com/AWeebTaku/Data-Quality-Monitor.git && cd Data-Quality-Monitor
uv sync && (cd web && npm install)

# database (Linux; macOS: createdb dqm)
sudo -u postgres psql -c "CREATE USER dqm WITH PASSWORD 'change-me';" -c "CREATE DATABASE dqm OWNER dqm;"

# settings: copy the template, then edit .env (paste a key from the command below, set the database password)
cp .env.example .env
uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# three terminals, from the project folder
uv run uvicorn dqm.api:app --port 8000        # the API (docs at /docs)
uv run dqm-worker                             # scheduled runs and "no run received" alerts
(cd web && npm run build && npm start)        # the web dashboard on http://localhost:3000

uv run dqm-admin create-team "My team"        # prints the team's API key once: save it
```

Open <http://localhost:3000>, paste the key, and choose **New dataset**: upload a file, give it a PostgreSQL table (read-only user;
at most 100,000 rows per run, larger tables are block-sampled; schedules every 5 minutes or more), or use a runner. Other admin
commands: `rotate-key NAME`, `delete-team NAME`, `list-teams`.

`.env` (git-ignored, read by every command run from the project folder; real environment variables win):

| Setting | What it is |
|---|---|
| `DQM_DB_DSN` | PostgreSQL connection string, `postgresql://dqm:change-me@localhost:5432/dqm` |
| `DQM_SECRET_KEY` | Fernet key that encrypts stored connection strings. **Keep a copy.** |
| `DQM_PUBLIC_URL` | the dashboard's address, `http://localhost:3000` (or set `DQM_ALERT_VERIFICATION=off` for a single team) |
| `DQM_ALLOW_PRIVATE_SOURCES` | `1` lets datasets read databases on localhost or your network (self-hosting only) |

Email alerts need `DQM_SMTP_HOST`, `DQM_SMTP_PORT`, `DQM_SMTP_USER`, `DQM_SMTP_PASS`, `DQM_SMTP_FROM`. The first time an address is used it gets one
confirmation message; nothing else is sent until it confirms.

| Problem | Fix |
|---|---|
| `DQM_DB_DSN is not set`, `DQM_SECRET_KEY is not set` | create `.env` and run from the project folder |
| `password authentication failed`, `connection refused` | PostgreSQL is down or the password or port is wrong; test with `psql "$DQM_DB_DSN"` |
| dashboard cannot reach the service | start the API; if it is not on port 8000, set `DQM_API=http://localhost:PORT` before starting the dashboard |
| "private or local address" adding a source | set `DQM_ALLOW_PRIVATE_SOURCES=1` for local databases |
| Fedora rejects password logins on `localhost` | in `/var/lib/pgsql/data/pg_hba.conf` change the `ident` entries for `127.0.0.1/32` and `::1/128` to `scram-sha-256`, then restart PostgreSQL |

### C. Bring your own runner

For teams that cannot hand over data or credentials. Create a dataset with **no source**, then on a machine you control (the `dqm`
tool from section A, with `[pg]` for PostgreSQL):

```bash
export DQM_API_KEY=<team key>
export DQM_PG_DSN=postgresql://readonly@host/db          # stays on your machine
dqm --pg-table public.orders --server https://dqm.example.com --dataset 7     # or a file: dqm orders.parquet ...
```

It downloads the dataset's settings and recent summaries, runs the checks locally and uploads only the result. Schedule it with
cron or Task Scheduler (the app's runner page can), and set "Expect a run at least every N minutes" so you are emailed if it goes
quiet. **Sent:** column names and types, row count, duplicate rate, each column's share of empty values, a 50-point sketch of
numeric distributions (never min or max), whether the read was a sample, and the issue messages. **Never sent:** cell values,
text contents, your connection string. `--dry-run` prints exactly what would be sent and sends nothing.

## Detection quality

Known problems injected into generated data (200 seeds, 12 prior runs; method and tables in [`eval/RESULTS.md`](eval/RESULTS.md)):

| Injected | Caught |
|---|---|
| column dropped or retyped | 100% |
| mean shifts 0.25 sd (0.1 sd) | 100% (0%) |
| 5 extra points of empty values (2) | 100% (44%) |
| 1% duplicate rows (0.5%) | 100% (0%) |
| row count falls 60% (30%) | 100% (28%) |

False alarms on clean data: about 4% in a dataset's first week, about 0% from 12 runs on. Reproduce with `uv run python eval/run_eval.py`.
It is generated data: use the numbers for relative strengths, and recheck thresholds on yours.

## Privacy and security

- **Read-only.** Sources are read in read-only sessions; uploads are analyzed and discarded.
- **Encrypted credentials** (`DQM_SECRET_KEY`), never returned by the API. Teams are isolated by API key (stored hashed, shown once).
- **Hosted sources are restricted** to public addresses (no loopback, private ranges, cloud metadata or unix sockets) and checked on every run; `DQM_ALLOW_PRIVATE_SOURCES=1` relaxes this for self-hosting.
- **Uploads are sandboxed** in a child process with no secrets and, on Linux, memory and CPU ceilings.
- **Email is opt-in** with a stop-all link and daily caps. All inputs are size-limited and validated.
- **The app's web view is read-only**: two GET routes behind an access code, everything else refused. It is plain HTTP, so keep it on a trusted network. Run the web dashboard behind HTTPS in production.

Limits are set with `DQM_*` variables (datasets per team, upload size, rate limits, ...); see `dqm/limits.py`.

## Development

```bash
uv sync && uv run pytest                    # API and CLI tests; they start a throwaway PostgreSQL
(cd web && npm run build)                   # type-checks and builds the dashboard
(cd desktop && npm test && npm run build)   # the desktop app's React tests, type-check and build
(cd desktop/src-tauri && cargo test)        # its Rust tests (build the React app first: the binary embeds desktop/dist)
uv run python e2e/stack.py                  # browser tests (needs Chrome and `cd e2e && npm install`)
```

```
dqm/        Python package: core checks, cli, api (FastAPI), worker, pg reader, sandbox, alerts, admin, envfile
web/        the web dashboard of the CLI route (Next.js)
desktop/    the desktop app: React + TypeScript + Vite + Tailwind CSS v4 interface (src/), Rust backend (src-tauri/)
site/       the landing page, published with GitHub Pages
brand/      the icon source; packaging/  Arch and desktop-entry files for the Linux builds
tests/ e2e/ eval/   tests, browser tests, detection evaluation
```

The API (docs at `/docs`) takes `Authorization: Bearer <team key>`: `POST/GET /datasets`, `GET/PUT/DELETE /datasets/{id}`,
`POST /datasets/{id}/run` and `/upload`, `GET/DELETE /datasets/{id}/runs`, and the runner endpoints `/spec` and `/results`.

**Desktop app stack.** React 19 and TypeScript on Vite, styled with Tailwind CSS v4 (design tokens shared with the dashboard and
site), React Router (hash routes), TanStack Query for everything the Rust side reports, Zustand for settings and per-page output,
Phosphor icons, tested with Vitest and Testing Library. Each Rust command has one typed wrapper in `desktop/src/lib/tauri.ts`.

**Releases.** Pushing a tag such as `desktop-v0.1.0` runs `.github/workflows/desktop-release.yml`, which builds Windows, macOS,
Debian/Ubuntu, Fedora, AppImage and Arch packages into a draft release. The landing page deploys from `site/` on every push to `main`.

## Known limits

- Drift compares against the last 14 runs, so a sudden change is flagged for about a week and then becomes normal; add a `min`/`max` rule to catch slow movement. Only numeric columns get drift checks.
- Hard to catch: shifts under about 0.25 sd, duplicates under 1%, empty-value increases under 2 points, row-count changes under about 30%.
- PostgreSQL is the only database source (CSV and Parquet work everywhere). Sampled tables undercount duplicates and switch the row-count check off.
- One run reads at most 2,000 columns and 100,000 rows by default (1,000,000 maximum); each dataset keeps its newest 1,000 runs.
- The worker is a single loop (run a second one if a slow database delays others), and the "no run received" alert lives in it.
- Admin is command-line only: no self-service signup, one key per team.
- Tested on Linux. The desktop app's Windows and macOS install steps, the release builds and use behind a reverse proxy are untested.
- The desktop app talks to PostgreSQL without TLS (local or trusted-network databases), and its shared web view uses a single access code.
- Not on PyPI yet: install from a clone, or through the app.

## License

[MIT](LICENSE)
