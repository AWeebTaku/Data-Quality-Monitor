//! Desktop app: installs what the service needs, sets it up, runs it, and manages datasets (Option 2),
//! installs the command-line tool, and sets up "bring your own runner" (Option 3).
//! The window is plain HTML in ../ui; this file does the work. Also runs headless for schedules: `dqm-desktop --run-profile NAME`.
#![cfg_attr(all(not(debug_assertions), target_os = "windows"), windows_subsystem = "windows")]
mod ops;

use ops::{Profile, Settings};
use serde::Serialize;
use serde_json::Value;
use std::collections::{BTreeMap, HashMap};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use tauri::{AppHandle, Emitter, Manager, State};

type R<T> = Result<T, String>;

/// Where the Python programs come from when this app is not run from a clone of the repository.
const REPO: &str = "https://github.com/AWeebTaku/Data-Quality-Monitor";

struct Svc {
    pid: Mutex<Option<u32>>,
    stop: AtomicBool,
}

struct Viewer {
    stop: Arc<AtomicBool>,
    urls: Vec<String>,
}

#[derive(Default)]
struct AppState {
    svcs: Mutex<HashMap<String, Arc<Svc>>>,
    viewer: Mutex<Option<Viewer>>,
}

// ---------- files and places ----------
fn app_dir() -> PathBuf {
    let d = std::env::var_os("DQM_DESKTOP_DIR").map(PathBuf::from).unwrap_or_else(|| dirs::config_dir().unwrap_or_else(|| PathBuf::from(".")).join("dqm-desktop"));
    let _ = std::fs::create_dir_all(&d);
    d
}

/// The cloned repository when the app runs from one (developers), else the app's own folder. `.env` lives here and the
/// Python programs run from here, so they find it.
fn repo_root() -> Option<PathBuf> {
    let from_exe = std::env::current_exe().ok().and_then(|e| ops::find_root(&e));
    from_exe.or_else(|| std::env::current_dir().ok().and_then(|d| ops::find_root(&d)))
}

fn workdir() -> PathBuf {
    repo_root().unwrap_or_else(app_dir)
}

fn write_private(path: &Path, text: &str) -> R<()> {
    let mut o = std::fs::OpenOptions::new();
    o.write(true).create(true).truncate(true);
    #[cfg(unix)]
    std::os::unix::fs::OpenOptionsExt::mode(&mut o, 0o600); // holds secrets: owner only
    let mut f = o.open(path).map_err(|e| format!("cannot write {}: {e}", path.display()))?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = f.set_permissions(std::fs::Permissions::from_mode(0o600));
    }
    f.write_all(text.as_bytes()).map_err(|e| e.to_string())
}

fn profiles_file() -> PathBuf {
    app_dir().join("profiles.json")
}

fn load_profiles() -> BTreeMap<String, Profile> {
    std::fs::read_to_string(profiles_file()).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or_default()
}

// ---------- finding programs ----------
fn exe(name: &str) -> String {
    if cfg!(windows) { format!("{name}.exe") } else { name.to_string() }
}

/// A GUI app often starts with a thinner PATH than a terminal, so also look where installers put things.
fn find_prog(name: &str) -> Option<PathBuf> {
    let mut dirs: Vec<PathBuf> = std::env::var_os("PATH").map(|p| std::env::split_paths(&p).collect()).unwrap_or_default();
    if let Some(h) = dirs::home_dir() {
        dirs.extend([h.join(".local/bin"), h.join(".cargo/bin")]);
    }
    dirs.extend(["/opt/homebrew/bin", "/usr/local/bin"].map(PathBuf::from));
    dirs.into_iter().map(|d| d.join(exe(name))).find(|p| p.is_file())
}

fn uv_path() -> PathBuf {
    find_prog("uv").unwrap_or_else(|| PathBuf::from("uv"))
}

/// A program installed with `uv tool install`.
fn find_tool(name: &str) -> Option<PathBuf> {
    find_prog(name).or_else(|| {
        let out = Command::new(uv_path()).args(["tool", "dir", "--bin"]).output().ok()?;
        let d = PathBuf::from(String::from_utf8_lossy(&out.stdout).trim());
        Some(d.join(exe(name))).filter(|p| p.is_file())
    })
}

/// How to run one of the Python programs: through `uv run` inside a clone, else the installed copy.
fn tool_argv(name: &str, args: &[String]) -> (String, Vec<String>) {
    if repo_root().is_some() {
        let mut a = vec!["run".to_string(), name.to_string()];
        a.extend_from_slice(args);
        (uv_path().to_string_lossy().into(), a)
    } else {
        (find_tool(name).unwrap_or_else(|| PathBuf::from(name)).to_string_lossy().into(), args.to_vec())
    }
}

fn tool_command(name: &str, args: &[String]) -> Command {
    let (prog, a) = tool_argv(name, args);
    let mut c = Command::new(prog);
    c.args(a).current_dir(workdir());
    c
}

fn cmd_ok(prog: impl AsRef<std::ffi::OsStr>, arg: &str) -> bool {
    Command::new(prog).arg(arg).stdout(Stdio::null()).stderr(Stdio::null()).status().map(|s| s.success()).unwrap_or(false)
}

// ---------- processes ----------
fn pump(app: &AppHandle, label: &str, r: impl std::io::Read + Send + 'static) {
    let (app, label) = (app.clone(), label.to_string());
    std::thread::spawn(move || {
        for line in BufReader::new(r).lines().map_while(Result::ok) {
            let _ = app.emit("log", format!("[{label}] {line}"));
        }
    });
}

fn spawn_logged(app: &AppHandle, label: &str, cmd: &mut Command) -> std::io::Result<Child> {
    cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    #[cfg(unix)]
    std::os::unix::process::CommandExt::process_group(cmd, 0); // own group, so Stop can end `uv` and the program it started
    let mut c = cmd.spawn()?;
    pump(app, label, c.stdout.take().unwrap());
    pump(app, label, c.stderr.take().unwrap());
    Ok(c)
}

fn kill_tree(pid: u32) {
    #[cfg(unix)]
    unsafe {
        libc::kill(-(pid as i32), libc::SIGTERM);
    }
    #[cfg(windows)]
    let _ = Command::new("taskkill").args(["/PID", &pid.to_string(), "/T", "/F"]).output();
}

fn stop_all(state: &AppState) {
    for s in state.svcs.lock().unwrap().values() {
        s.stop.store(true, Ordering::SeqCst);
        if let Some(p) = *s.pid.lock().unwrap() {
            kill_tree(p);
        }
    }
}

fn runner_command(p: &Profile, dry: bool) -> Command {
    let (args, env) = ops::runner_args(p, dry);
    let mut c = tool_command("dqm", &args);
    c.envs(env);
    c
}

// ---------- requirements ----------
#[derive(Serialize)]
struct Prereq {
    id: &'static str,
    label: &'static str,
    ok: bool,
    required: bool,
    detail: String,
}

fn os_release() -> String {
    std::fs::read_to_string("/etc/os-release").unwrap_or_default()
}

fn postgres_installed() -> bool {
    if find_prog("psql").is_some() || find_prog("postgres").is_some() {
        return true;
    }
    ["/usr/lib/postgresql", "/usr/lib/postgres", "/opt/homebrew/opt/postgresql@16", "/opt/homebrew/opt/postgresql@17", "/usr/local/opt/postgresql@16",
     "/Library/PostgreSQL", "C:\\Program Files\\PostgreSQL"].iter().any(|p| Path::new(p).exists())
}

fn postgres_running() -> bool {
    use std::net::{SocketAddr, TcpStream};
    TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], 5432)), std::time::Duration::from_millis(800)).is_ok()
}

#[tauri::command]
fn system_info() -> Value {
    let os = std::env::consts::OS;
    let pm = if os == "linux" { ops::package_manager(&os_release()) } else if os == "macos" { Some("brew") } else if os == "windows" { Some("winget") } else { None };
    serde_json::json!({ "os": os, "package_manager": pm, "clone": repo_root().map(|p| p.to_string_lossy().to_string()), "workdir": workdir().to_string_lossy() })
}

#[tauri::command]
fn prereqs() -> Vec<Prereq> {
    let uv = find_prog("uv").is_some();
    let git = cmd_ok("git", "--version");
    let installed = postgres_installed();
    let mut v = vec![
        Prereq { id: "uv", label: "uv (installs and runs the Python service)", ok: uv, required: true,
                 detail: if uv { "found".into() } else { "not found. It will install Python for you too.".into() } },
        Prereq { id: "git", label: "git (downloads the service from GitHub)", ok: git, required: true, detail: if git { "found".into() } else { "not found".into() } },
        Prereq { id: "postgres", label: "PostgreSQL 13+ (the service's database)", ok: installed, required: true,
                 detail: if installed { "found".into() } else { "not found".into() } },
    ];
    if installed {
        let up = postgres_running();
        v.push(Prereq { id: "pg-start", label: "PostgreSQL is running", ok: up, required: true, detail: if up { "accepting connections on port 5432".into() } else { "installed but not running".into() } });
    }
    if repo_root().is_some() {
        let node = cmd_ok(if cfg!(windows) { "node.exe" } else { "node" }, "--version");
        v.push(Prereq { id: "node", label: "Node.js 20+ (only for the optional web check-up page)", ok: node, required: false,
                        detail: if node { "found".into() } else { "not found; skip it unless you want the web page".into() } });
    }
    v
}

/// What installing `id` would run: (text shown to the person first, program, arguments).
fn install_command(id: &str, admin_password: &str) -> R<(String, String, Vec<String>)> {
    let s = |v: &[&str]| v.iter().map(|x| x.to_string()).collect::<Vec<_>>();
    let sh = |script: &str, root: bool| -> (String, String, Vec<String>) {
        if root {
            (format!("pkexec sh -c '{script}'"), "pkexec".into(), s(&["sh", "-c", script]))
        } else {
            (script.to_string(), "sh".into(), s(&["-c", script]))
        }
    };
    match (std::env::consts::OS, id) {
        ("windows", "uv") => {
            let ps = "irm https://astral.sh/uv/install.ps1 | iex";
            Ok((format!("powershell -ExecutionPolicy ByPass -c \"{ps}\""), "powershell".into(), s(&["-ExecutionPolicy", "ByPass", "-c", ps])))
        }
        (_, "uv") => Ok(sh("curl -LsSf https://astral.sh/uv/install.sh | sh", false)),
        ("windows", "git") => {
            let a = s(&["install", "--id", "Git.Git", "-e", "--silent", "--accept-package-agreements", "--accept-source-agreements"]);
            Ok((format!("winget {}", a.join(" ")), "winget".into(), a))
        }
        ("windows", "postgres") => {
            if admin_password.is_empty() {
                return Err("Type a password for the PostgreSQL admin user (the 'Admin password' box in step 1) first; the installer needs one.".into());
            }
            let ov = format!("--mode unattended --superpassword {}", admin_password);
            let a = vec!["install".into(), "--id".into(), "PostgreSQL.PostgreSQL.16".into(), "-e".into(), "--accept-package-agreements".into(),
                         "--accept-source-agreements".into(), "--override".into(), ov];
            Ok((format!("winget install --id PostgreSQL.PostgreSQL.16 -e --override \"--mode unattended --superpassword ****\""), "winget".into(), a))
        }
        ("windows", "pg-start") => Err("On Windows PostgreSQL starts by itself; if it is not running, open Services and start 'postgresql-x64-16'.".into()),
        ("macos", "git") => Ok(sh("xcode-select --install || brew install git", false)),
        ("macos", "postgres") => Ok(sh("brew install postgresql@16 && brew services start postgresql@16", false)),
        ("macos", "pg-start") => Ok(sh("brew services start postgresql@16", false)),
        ("linux", "git" | "postgres" | "pg-start") => {
            let pm = ops::package_manager(&os_release()).ok_or("This Linux distribution is not recognised. Install it with your package manager, then click Re-check.")?;
            let script = ops::linux_script(pm, id).ok_or("nothing to run")?;
            if find_prog("pkexec").is_none() {
                return Err(format!("pkexec (polkit) is needed to ask for your password. Run this yourself as root, then Re-check:\n{script}"));
            }
            Ok(sh(&script, true))
        }
        _ => Err("Cannot install this automatically on this system.".into()),
    }
}

#[tauri::command]
fn install_preview(id: String, admin_password: String) -> R<String> {
    install_command(&id, &admin_password).map(|c| c.0)
}

#[tauri::command]
fn run_install(app: AppHandle, id: String, admin_password: String) -> R<()> {
    let (shown, prog, args) = install_command(&id, &admin_password)?;
    let _ = app.emit("log", format!("[install] $ {shown}"));
    let mut child = spawn_logged(&app, "install", Command::new(&prog).args(&args)).map_err(|e| format!("could not run {prog}: {e}"))?;
    std::thread::spawn(move || {
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        let _ = app.emit("install-done", (id, code));
    });
    Ok(())
}

// ---------- the Python programs ----------
#[tauri::command]
fn tool_status() -> Value {
    serde_json::json!({
        "service": repo_root().is_some() || (find_tool("dqm-worker").is_some() && find_tool("dqm-api").is_some()),
        "cli": repo_root().is_some() || find_tool("dqm").is_some(),
        "cli_on_path": find_prog("dqm").is_some(),
        "clone": repo_root().is_some(),
    })
}

/// `kind`: "service" (API, worker, admin and the dqm command) or "cli" (just the lighter dqm command, for runner machines).
#[tauri::command]
fn install_tool(app: AppHandle, kind: String) -> R<()> {
    let spec = match kind.as_str() {
        "service" => format!("dqm[server] @ git+{REPO}"),
        "cli" => format!("dqm[pg] @ git+{REPO}"),
        _ => return Err("unknown kind".into()),
    };
    let uv = uv_path();
    if !cmd_ok(&uv, "--version") {
        return Err("Install uv first (step 0).".into());
    }
    std::thread::spawn(move || {
        let _ = app.emit("log", format!("[install] $ uv tool install --force \"{spec}\""));
        let mut ok = false;
        if let Ok(mut c) = spawn_logged(&app, "install", Command::new(&uv).args(["tool", "install", "--force", &spec])) {
            ok = c.wait().map(|s| s.success()).unwrap_or(false);
        }
        if ok {
            let _ = app.emit("log", "[install] $ uv tool update-shell (puts the commands on your PATH for new terminals)".to_string());
            if let Ok(mut c) = spawn_logged(&app, "install", Command::new(&uv).args(["tool", "update-shell"])) {
                let _ = c.wait();
            }
        }
        let _ = app.emit("tool-done", (kind, ok));
    });
    Ok(())
}

#[tauri::command]
fn cli_help() -> R<String> {
    let out = tool_command("dqm", &["--help".to_string()]).output().map_err(|_| "The command-line tool is not installed yet.".to_string())?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).lines().last().unwrap_or("could not read the help").to_string());
    }
    Ok(String::from_utf8_lossy(&out.stdout).to_string())
}

// ---------- settings, database, team ----------
#[tauri::command]
fn gen_secret() -> String {
    ops::gen_secret()
}

#[tauri::command]
fn load_settings() -> Settings {
    let text = std::fs::read_to_string(workdir().join(".env")).unwrap_or_default();
    ops::settings_from_env(&ops::parse_env(&text))
}

#[tauri::command]
fn save_settings(s: Settings) -> R<String> {
    if s.secret.trim().is_empty() {
        return Err("Generate a secret key first.".into());
    }
    let path = workdir().join(".env");
    let old = ops::parse_env(&std::fs::read_to_string(&path).unwrap_or_default());
    write_private(&path, &ops::render_env(&old, &ops::env_values(&s)))?;
    Ok(format!("Saved {} (readable only by you). Back up the secret key.", path.display()))
}

fn pg_config(host: &str, port: u16, user: &str, password: &str, db: &str) -> postgres::Config {
    let mut c = postgres::Config::new();
    c.host(host).port(port).user(user).dbname(db).connect_timeout(std::time::Duration::from_secs(5));
    if !password.is_empty() {
        c.password(password);
    }
    c
}

fn pg_err(e: postgres::Error) -> String {
    if let Some(d) = e.as_db_error() {
        return d.message().to_string();
    }
    let mut s = e.to_string();
    let mut cur = std::error::Error::source(&e);
    while let Some(x) = cur {
        s += &format!(": {x}");
        cur = x.source();
    }
    s
}

#[tauri::command]
async fn test_db(s: Settings) -> R<String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut c = pg_config(&s.host, s.port, &s.user, &s.password, &s.name).connect(postgres::NoTls).map_err(pg_err)?;
        let v: String = c.query_one("SHOW server_version", &[]).map_err(pg_err)?.get(0);
        Ok(format!("Connected to PostgreSQL {v}."))
    })
    .await
    .map_err(|e| e.to_string())?
}

/// Create the user and database. With an admin password it connects as that admin; without one it uses the PostgreSQL
/// system account (Linux: asks for your password via polkit; macOS: your own account).
#[tauri::command]
async fn create_db(s: Settings, admin_user: String, admin_password: String) -> R<String> {
    if s.password.is_empty() {
        return Err("Choose a database password first.".into());
    }
    tauri::async_runtime::spawn_blocking(move || {
        if admin_password.is_empty() && std::env::consts::OS != "windows" {
            let mut c = if std::env::consts::OS == "linux" {
                if find_prog("pkexec").is_none() {
                    return Err("pkexec is not installed; enter the PostgreSQL admin password instead.".to_string());
                }
                let mut c = Command::new("pkexec");
                c.args(["runuser", "-u", "postgres", "--", "psql"]);
                c
            } else {
                Command::new(find_prog("psql").or_else(|| ["/opt/homebrew/opt/postgresql@16/bin/psql", "/usr/local/opt/postgresql@16/bin/psql"].iter().map(PathBuf::from).find(|p| p.exists())).unwrap_or("psql".into()))
            };
            c.args(["-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", "postgres"]).stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped());
            let mut child = c.spawn().map_err(|e| format!("could not start psql: {e}"))?;
            child.stdin.take().unwrap().write_all(ops::system_db_sql(&s.user, &s.password, &s.name).as_bytes()).map_err(|e| e.to_string())?;
            let out = child.wait_with_output().map_err(|e| e.to_string())?;
            if !out.status.success() {
                return Err(String::from_utf8_lossy(&out.stderr).lines().last().unwrap_or("psql failed (was the password prompt cancelled?)").to_string());
            }
            return Ok(format!("Database '{}' and user '{}' are ready.", s.name, s.user));
        }
        let mut c = pg_config(&s.host, s.port, &admin_user, &admin_password, "postgres").connect(postgres::NoTls).map_err(pg_err)?;
        let role = if c.query_opt("SELECT 1 FROM pg_roles WHERE rolname=$1", &[&s.user]).map_err(pg_err)?.is_some() { "ALTER" } else { "CREATE" };
        c.batch_execute(&format!("{role} ROLE {} WITH LOGIN PASSWORD {}", ops::quote_ident(&s.user), ops::quote_literal(&s.password))).map_err(pg_err)?;
        if c.query_opt("SELECT 1 FROM pg_database WHERE datname=$1", &[&s.name]).map_err(pg_err)?.is_none() {
            c.batch_execute(&format!("CREATE DATABASE {} OWNER {}", ops::quote_ident(&s.name), ops::quote_ident(&s.user))).map_err(pg_err)?;
        }
        Ok(format!("Database '{}' and user '{}' are ready.", s.name, s.user))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn create_team(s: Settings, name: String) -> R<String> {
    if name.trim().is_empty() {
        return Err("Enter a team name.".into());
    }
    save_settings(s)?; // dqm-admin reads the saved .env
    tauri::async_runtime::spawn_blocking(move || {
        let out = tool_command("dqm-admin", &["create-team".into(), name.trim().into()]).output()
            .map_err(|_| "The service is not installed yet (step 0).".to_string())?;
        let text = String::from_utf8_lossy(&out.stdout).to_string();
        match text.lines().find(|l| l.starts_with("dqm_")) {
            Some(k) if out.status.success() => Ok(k.trim().to_string()),
            _ => Err(String::from_utf8_lossy(&out.stderr).lines().last().unwrap_or("could not create the team").to_string()),
        }
    })
    .await
    .map_err(|e| e.to_string())?
}

// ---------- services ----------
struct Step {
    prog: String,
    args: Vec<String>,
    cwd: PathBuf,
    env: Vec<(String, String)>,
}

fn steps(name: &str, api: u16, web: u16) -> R<Vec<Step>> {
    let w = workdir();
    let tool = |n: &str, a: Vec<String>| {
        let (prog, args) = tool_argv(n, &a);
        Step { prog, args, cwd: w.clone(), env: vec![] }
    };
    let s = |v: &[&str]| v.iter().map(|x| x.to_string()).collect::<Vec<_>>();
    Ok(match name {
        "API" if repo_root().is_some() => vec![tool("uvicorn", s(&["dqm.api:app", "--port", &api.to_string()]))],
        "API" => vec![tool("dqm-api", s(&["--port", &api.to_string()]))],
        "Worker" => vec![tool("dqm-worker", vec![])],
        "Dashboard" => {
            let root = repo_root().ok_or("The web check-up page needs a clone of the repository.")?;
            let npm = if cfg!(windows) { "npm.cmd" } else { "npm" }.to_string();
            let webdir = root.join("web");
            let env = vec![("DQM_API".to_string(), format!("http://localhost:{api}"))];
            let st = |args: &[&str], env: &Vec<(String, String)>| Step { prog: npm.clone(), args: s(args), cwd: webdir.clone(), env: env.clone() };
            let mut v = vec![];
            if !webdir.join("node_modules").exists() {
                v.push(st(&["install"], &vec![]));
            }
            if !webdir.join(".next").join("BUILD_ID").exists() {
                v.push(st(&["run", "build"], &env));
            }
            v.push(st(&["start", "--", "-p", &web.to_string()], &env));
            v
        }
        _ => return Err(format!("unknown service {name}")),
    })
}

#[tauri::command]
fn start_service(app: AppHandle, state: State<'_, AppState>, name: String, api_port: u16, web_port: u16) -> R<()> {
    if !workdir().join(".env").exists() {
        return Err("Save the settings first.".into());
    }
    let plan = steps(&name, api_port, web_port)?;
    let svc = Arc::new(Svc { pid: Mutex::new(None), stop: AtomicBool::new(false) });
    {
        let mut m = state.svcs.lock().unwrap();
        if m.contains_key(&name) {
            return Err(format!("{name} is already running."));
        }
        m.insert(name.clone(), svc.clone());
    }
    let _ = app.emit("services", ());
    std::thread::spawn(move || {
        let _ = app.emit("log", format!("[{name}] starting"));
        for st in plan {
            if svc.stop.load(Ordering::SeqCst) {
                break;
            }
            let _ = app.emit("log", format!("[{name}] $ {} {}", Path::new(&st.prog).file_name().map(|f| f.to_string_lossy().to_string()).unwrap_or_default(), st.args.join(" ")));
            let mut child = match spawn_logged(&app, &name, Command::new(&st.prog).args(&st.args).current_dir(&st.cwd).envs(st.env)) {
                Ok(c) => c,
                Err(e) => {
                    let _ = app.emit("log", format!("[{name}] could not start {}: {e} (is it installed?)", st.prog));
                    break;
                }
            };
            *svc.pid.lock().unwrap() = Some(child.id());
            let ok = child.wait().map(|s| s.success()).unwrap_or(false);
            *svc.pid.lock().unwrap() = None;
            if !ok {
                break;
            }
        }
        let _ = app.emit("log", format!("[{name}] stopped"));
        app.state::<AppState>().svcs.lock().unwrap().remove(&name);
        let _ = app.emit("services", ());
    });
    Ok(())
}

#[tauri::command]
fn stop_service(state: State<'_, AppState>, name: String) {
    if let Some(s) = state.svcs.lock().unwrap().get(&name) {
        s.stop.store(true, Ordering::SeqCst);
        if let Some(p) = *s.pid.lock().unwrap() {
            kill_tree(p);
        }
    }
}

#[tauri::command]
fn running_services(state: State<'_, AppState>) -> Vec<String> {
    state.svcs.lock().unwrap().keys().cloned().collect()
}

#[tauri::command]
fn open_dashboard(web_port: u16) -> R<()> {
    open::that(format!("http://localhost:{web_port}")).map_err(|e| e.to_string())
}

// ---------- talking to the API (datasets, runs) ----------
fn api_result(r: Result<ureq::Response, ureq::Error>) -> R<Value> {
    match r {
        Ok(resp) => {
            let t = resp.into_string().map_err(|e| e.to_string())?;
            if t.trim().is_empty() { Ok(Value::Null) } else { serde_json::from_str(&t).map_err(|e| e.to_string()) }
        }
        Err(ureq::Error::Status(code, resp)) => {
            let t = resp.into_string().unwrap_or_default();
            let detail = serde_json::from_str::<Value>(&t).ok().and_then(|v| v.get("detail").or(v.get("error")).cloned()).map(|d| d.to_string().trim_matches('"').to_string()).unwrap_or(t);
            Err(format!("the service said {code}: {}", detail.chars().take(400).collect::<String>()))
        }
        Err(e) => Err(format!("cannot reach the service ({e}). Is it running (step 5)?")),
    }
}

#[tauri::command]
async fn api(port: u16, key: String, method: String, path: String, body: Option<Value>) -> R<Value> {
    tauri::async_runtime::spawn_blocking(move || {
        let req = ureq::request(&method, &format!("http://127.0.0.1:{port}{path}")).set("Authorization", &format!("Bearer {key}")).timeout(std::time::Duration::from_secs(180));
        api_result(match body {
            Some(b) => req.send_json(b),
            None => req.call(),
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn api_upload(port: u16, key: String, id: u64, path: String) -> R<Value> {
    tauri::async_runtime::spawn_blocking(move || {
        let data = std::fs::read(&path).map_err(|e| format!("cannot read {path}: {e}"))?;
        let name = Path::new(&path).file_name().map(|f| f.to_string_lossy().to_string()).unwrap_or("data.csv".into());
        let (ct, body) = ops::multipart("file", &name, &data);
        api_result(ureq::post(&format!("http://127.0.0.1:{port}/datasets/{id}/upload")).set("Authorization", &format!("Bearer {key}")).set("Content-Type", &ct)
            .timeout(std::time::Duration::from_secs(300)).send_bytes(&body))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
fn get_cfg() -> Value {
    std::fs::read_to_string(app_dir().join("config.json")).ok().and_then(|t| serde_json::from_str(&t).ok()).unwrap_or(Value::Null)
}

#[tauri::command]
fn set_cfg(v: Value) -> R<()> {
    write_private(&app_dir().join("config.json"), &serde_json::to_string_pretty(&v).unwrap())
}

// ---------- the read-only web view (can be shared on the network) ----------
const VIEWER_PAGE: &str = include_str!("../viewer.html");

fn lan_ip() -> Option<String> {
    let s = std::net::UdpSocket::bind("0.0.0.0:0").ok()?;
    s.connect("10.255.255.255:1").ok()?; // no packet is sent; this only picks the outgoing interface
    Some(s.local_addr().ok()?.ip().to_string())
}

fn same(a: &str, b: &str) -> bool {
    a.len() == b.len() && a.bytes().zip(b.bytes()).fold(0u8, |d, (x, y)| d | (x ^ y)) == 0
}

/// Only two GET routes exist, and both need the access code: the dataset list and one dataset's runs. Nothing can be changed.
fn viewer_route(url: &str) -> Option<String> {
    let path = url.split('?').next().unwrap_or("");
    let rest = path.strip_prefix("/data")?;
    if rest == "/datasets" {
        return Some("/datasets".into());
    }
    let id = rest.strip_prefix("/datasets/")?.strip_suffix("/runs")?;
    (!id.is_empty() && id.len() < 12 && id.bytes().all(|b| b.is_ascii_digit())).then(|| format!("/datasets/{id}/runs"))
}

fn viewer_handle(req: tiny_http::Request, api_port: u16, code: &str) {
    use tiny_http::{Header, Method, Response};
    let h = |k: &str, v: &str| Header::from_bytes(k.as_bytes(), v.as_bytes()).unwrap();
    let url = req.url().to_string();
    let path = url.split('?').next().unwrap_or("").to_string();
    if *req.method() != Method::Get {
        let _ = req.respond(Response::from_string("read-only").with_status_code(405));
    } else if path == "/" {
        let _ = req.respond(Response::from_string(VIEWER_PAGE).with_header(h("Content-Type", "text/html; charset=utf-8")).with_header(h("Cache-Control", "no-store"))
            .with_header(h("X-Content-Type-Options", "nosniff")).with_header(h("Referrer-Policy", "no-referrer"))
            .with_header(h("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'")));
    } else if let Some(api_path) = viewer_route(&url) {
        let given = req.headers().iter().find(|x| x.field.equiv("x-viewer-code")).map(|x| x.value.as_str().to_string()).unwrap_or_default();
        if !same(&given, code) {
            let _ = req.respond(Response::from_string("wrong access code").with_status_code(401));
            return;
        }
        let key = get_cfg().get("key").and_then(|k| k.as_str()).unwrap_or("").to_string();
        if key.is_empty() {
            let _ = req.respond(Response::from_string("the application has no team key yet").with_status_code(503));
            return;
        }
        let r = api_result(ureq::get(&format!("http://127.0.0.1:{api_port}{api_path}")).set("Authorization", &format!("Bearer {key}")).timeout(std::time::Duration::from_secs(20)).call());
        let _ = match r {
            Ok(v) => req.respond(Response::from_string(v.to_string()).with_header(h("Content-Type", "application/json")).with_header(h("Cache-Control", "no-store"))),
            Err(e) => req.respond(Response::from_string(e).with_status_code(502)),
        };
    } else {
        let _ = req.respond(Response::from_string("not found").with_status_code(404));
    }
}

/// Start the read-only view. `share` opens it to other computers on the network; otherwise only this computer can reach it.
#[tauri::command]
fn start_viewer(state: State<'_, AppState>, port: u16, share: bool, code: String, api_port: u16) -> R<Vec<String>> {
    let code = code.trim().to_string();
    if code.len() < 6 {
        return Err("Choose an access code of at least 6 characters.".into());
    }
    let mut slot = state.viewer.lock().unwrap();
    if slot.is_some() {
        return Err("The web view is already running.".into());
    }
    let addr = format!("{}:{port}", if share { "0.0.0.0" } else { "127.0.0.1" });
    let server = Arc::new(tiny_http::Server::http(&addr).map_err(|e| format!("cannot open port {port}: {e}"))?);
    let stop = Arc::new(AtomicBool::new(false));
    let (s2, st2) = (server.clone(), stop.clone());
    std::thread::spawn(move || {
        while !st2.load(Ordering::SeqCst) {
            match s2.recv_timeout(std::time::Duration::from_millis(500)) {
                Ok(Some(req)) => {
                    let code = code.clone();
                    std::thread::spawn(move || viewer_handle(req, api_port, &code));
                }
                Ok(None) => {}
                Err(_) => break,
            }
        }
    });
    let mut urls = vec![format!("http://localhost:{port}")];
    if share {
        if let Some(ip) = lan_ip() {
            urls.push(format!("http://{ip}:{port}"));
        }
    }
    *slot = Some(Viewer { stop, urls: urls.clone() });
    Ok(urls)
}

#[tauri::command]
fn stop_viewer(state: State<'_, AppState>) {
    if let Some(v) = state.viewer.lock().unwrap().take() {
        v.stop.store(true, Ordering::SeqCst);
    }
}

#[tauri::command]
fn viewer_status(state: State<'_, AppState>) -> Option<Vec<String>> {
    state.viewer.lock().unwrap().as_ref().map(|v| v.urls.clone())
}

// ---------- runner ----------
#[tauri::command]
fn list_profiles() -> BTreeMap<String, Profile> {
    load_profiles()
}

#[tauri::command]
fn save_profile(name: String, p: Profile) -> R<String> {
    if name.trim().is_empty() {
        return Err("Give this setup a name first.".into());
    }
    if let Some(e) = ops::validate_profile(&p) {
        return Err(e.into());
    }
    let mut all = load_profiles();
    all.insert(name.trim().to_string(), p);
    write_private(&profiles_file(), &serde_json::to_string_pretty(&all).unwrap())?;
    Ok(format!("Saved '{}' (including the key, readable only by you).", name.trim()))
}

#[tauri::command]
fn delete_profile(name: String) -> R<()> {
    let mut all = load_profiles();
    all.remove(&name);
    write_private(&profiles_file(), &serde_json::to_string_pretty(&all).unwrap())
}

#[tauri::command]
fn run_runner(app: AppHandle, p: Profile, dry: bool) -> R<()> {
    if let Some(e) = ops::validate_profile(&p) {
        return Err(e.into());
    }
    let mut cmd = runner_command(&p, dry);
    let mut child = spawn_logged(&app, "runner", &mut cmd).map_err(|_| "The command-line tool is not installed yet; install it in the first tab.".to_string())?;
    std::thread::spawn(move || {
        let code = child.wait().ok().and_then(|s| s.code()).unwrap_or(-1);
        let _ = app.emit("runner-done", (code, dry));
    });
    Ok(())
}

fn set_schedule_inner(name: &str, minutes: Option<u32>) -> R<String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?.to_string_lossy().to_string();
    if cfg!(windows) {
        let task = format!("dqm-{name}");
        let out = match minutes {
            None => Command::new("schtasks").args(["/Delete", "/TN", &task, "/F"]).output(),
            Some(m) => Command::new("schtasks").args(["/Create", "/SC", "MINUTE", "/MO", &m.to_string(), "/TN", &task, "/TR",
                                                      &format!("\"{exe}\" --run-profile \"{name}\""), "/F"]).output(),
        }
        .map_err(|e| e.to_string())?;
        return Ok(String::from_utf8_lossy(if out.status.success() { &out.stdout } else { &out.stderr }).trim().to_string());
    }
    let cur = Command::new("crontab").arg("-l").output().map_err(|_| "crontab is not installed on this machine".to_string())?;
    let existing = if cur.status.success() { String::from_utf8_lossy(&cur.stdout).to_string() } else { String::new() };
    let mut child = Command::new("crontab").arg("-").stdin(Stdio::piped()).stderr(Stdio::piped()).spawn().map_err(|e| e.to_string())?;
    child.stdin.take().unwrap().write_all(ops::cron_merge(&existing, &exe, name, minutes).as_bytes()).map_err(|e| e.to_string())?;
    let out = child.wait_with_output().map_err(|e| e.to_string())?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    Ok(match minutes { None => "Schedule removed.".into(), Some(m) => format!("Scheduled every {m} minutes.") })
}

#[tauri::command]
async fn set_schedule(name: String, minutes: Option<u32>) -> R<String> {
    if !load_profiles().contains_key(&name) {
        return Err("Save the setup first (the schedule runs the saved version).".into());
    }
    tauri::async_runtime::spawn_blocking(move || set_schedule_inner(&name, minutes)).await.map_err(|e| e.to_string())?
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    if a.len() == 3 && a[1] == "--run-profile" {
        // headless, started by cron / Task Scheduler
        let Some(p) = load_profiles().get(&a[2]).cloned() else {
            eprintln!("dqm: no saved runner profile named '{}'", a[2]);
            std::process::exit(2);
        };
        let code = runner_command(&p, false).status().ok().and_then(|s| s.code()).unwrap_or(2);
        std::process::exit(code);
    }
    tauri::Builder::default()
        .manage(AppState::default())
        .on_window_event(|w, ev| {
            if let tauri::WindowEvent::CloseRequested { .. } = ev {
                stop_all(&w.state::<AppState>());
                if let Some(v) = w.state::<AppState>().viewer.lock().unwrap().take() {
                    v.stop.store(true, Ordering::SeqCst);
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            system_info, prereqs, install_preview, run_install, tool_status, install_tool, cli_help, gen_secret, load_settings, save_settings,
            test_db, create_db, create_team, start_service, stop_service, running_services, open_dashboard, start_viewer, stop_viewer, viewer_status, api, api_upload, get_cfg, set_cfg,
            list_profiles, save_profile, delete_profile, run_runner, set_schedule
        ])
        .run(tauri::generate_context!())
        .expect("could not start the app");
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Needs a throwaway PostgreSQL: set DQM_TEST_PG_SOCKET to its unix-socket folder (skipped otherwise).
    #[test]
    fn creates_database_and_user_twice() {
        let Ok(sock) = std::env::var("DQM_TEST_PG_SOCKET") else { return };
        let s = Settings { host: sock, port: 5432, user: "dqmx".into(), password: "p@ss word'\"".into(), name: "dqmx".into(), ..Default::default() };
        let admin = std::env::var("DQM_TEST_PG_ADMIN").unwrap_or("postgres".into());
        for _ in 0..2 {
            // an admin password is not needed on the test server, so pass a dummy to take the connect-as-admin path
            let m = tauri::async_runtime::block_on(create_db(s.clone(), admin.clone(), "x".into())).unwrap();
            assert!(m.contains("ready"));
        }
        assert!(tauri::async_runtime::block_on(test_db(s.clone())).unwrap().starts_with("Connected"));
        let bad = Settings { name: "nosuchdb".into(), ..s };
        assert!(tauri::async_runtime::block_on(test_db(bad)).is_err());
    }

    #[test]
    fn install_preview_hides_the_windows_admin_password() {
        if std::env::consts::OS == "windows" {
            assert!(!install_preview("postgres".into(), "hunter2".into()).unwrap().contains("hunter2"));
        }
        assert!(install_command("nonsense", "").is_err());
    }

    #[test]
    fn viewer_only_allows_two_read_routes() {
        assert_eq!(viewer_route("/data/datasets").as_deref(), Some("/datasets"));
        assert_eq!(viewer_route("/data/datasets/12/runs?x=1").as_deref(), Some("/datasets/12/runs"));
        for bad in ["/data/datasets/12", "/data/datasets/../runs", "/data/datasets/1a/runs", "/data/datasets//runs", "/data/alerts/confirm", "/datasets", "/data/datasets/123456789012/runs"] {
            assert!(viewer_route(bad).is_none(), "{bad}");
        }
        assert!(same("abcdef", "abcdef") && !same("abcdef", "abcdeg") && !same("abc", "abcdef"));
    }

    fn http(port: u16, method: &str, path: &str, code: Option<&str>) -> (u16, String) {
        let r = ureq::request(method, &format!("http://127.0.0.1:{port}{path}"));
        let r = if let Some(c) = code { r.set("x-viewer-code", c) } else { r };
        match r.call() {
            Ok(x) => (x.status(), x.into_string().unwrap()),
            Err(ureq::Error::Status(c, x)) => (c, x.into_string().unwrap_or_default()),
            Err(e) => panic!("{e}"),
        }
    }

    #[test]
    fn viewer_serves_read_only_data_behind_a_code() {
        let dir = std::env::temp_dir().join(format!("dqm-viewer-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::env::set_var("DQM_DESKTOP_DIR", &dir);
        // a fake service that answers only if the right team key arrives
        let api = tiny_http::Server::http("127.0.0.1:0").unwrap();
        let api_port = api.server_addr().to_ip().unwrap().port();
        std::thread::spawn(move || {
            for r in api.incoming_requests() {
                let ok = r.headers().iter().any(|h| h.field.equiv("authorization") && h.value.as_str() == "Bearer team-key");
                let body = format!("[\"{}\"]", r.url());
                let _ = if ok { r.respond(tiny_http::Response::from_string(body)) } else { r.respond(tiny_http::Response::from_string("no").with_status_code(401)) };
            }
        });
        let view = Arc::new(tiny_http::Server::http("127.0.0.1:0").unwrap());
        let vport = view.server_addr().to_ip().unwrap().port();
        let v2 = view.clone();
        std::thread::spawn(move || {
            for r in v2.incoming_requests() {
                std::thread::spawn(move || viewer_handle(r, api_port, "secret-code"));
            }
        });
        assert_eq!(http(vport, "GET", "/", None).0, 200);
        assert!(http(vport, "GET", "/", None).1.contains("read-only view"));
        assert_eq!(http(vport, "GET", "/data/datasets", None).0, 401);
        assert_eq!(http(vport, "GET", "/data/datasets", Some("wrong")).0, 401);
        assert_eq!(http(vport, "GET", "/data/datasets", Some("secret-code")).0, 503); // no team key remembered yet
        std::fs::write(dir.join("config.json"), r#"{"key":"team-key"}"#).unwrap();
        assert_eq!(http(vport, "GET", "/data/datasets", Some("secret-code")), (200, "[\"/datasets\"]".to_string()));
        assert_eq!(http(vport, "GET", "/data/datasets/7/runs", Some("secret-code")).1, "[\"/datasets/7/runs\"]");
        assert_eq!(http(vport, "GET", "/data/datasets/7", Some("secret-code")).0, 404);
        assert_eq!(http(vport, "GET", "/datasets", Some("secret-code")).0, 404);
        for m in ["POST", "PUT", "DELETE"] {
            assert_eq!(http(vport, m, "/data/datasets", Some("secret-code")).0, 405, "{m}");
        }
        let _ = std::fs::remove_dir_all(&dir);
    }
}
