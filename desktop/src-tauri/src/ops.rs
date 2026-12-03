//! Pure helpers (no window, no processes) so they can be unit-tested.
use base64::{engine::general_purpose::URL_SAFE, Engine};
use percent_encoding::{percent_decode_str, utf8_percent_encode, NON_ALPHANUMERIC};
use rand::RngCore;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

/// Settings this app owns in `.env`. Anything else already in the file (SMTP, limits, ...) is kept untouched.
pub const MANAGED: [&str; 5] = ["DQM_DB_DSN", "DQM_SECRET_KEY", "DQM_PUBLIC_URL", "DQM_ALLOW_PRIVATE_SOURCES", "DQM_ALERT_VERIFICATION"];
pub const CRON_MARK: &str = "# dqm-runner:";

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct Settings {
    pub host: String,
    pub port: u16,
    pub user: String,
    pub password: String,
    pub name: String,
    pub secret: String,
    pub private_sources: bool,
    pub verify: bool,
    pub web_port: u16,
    pub api_port: u16,
}

#[derive(Serialize, Deserialize, Clone, Default)]
pub struct Profile {
    pub server: String,
    pub key: String,
    pub dataset: u64,
    pub source: String, // "file" or "pg"
    pub path: String,
    pub table: String,
    pub pg_dsn: String,
    pub row_limit: u64,
}

pub fn enc(s: &str) -> String {
    utf8_percent_encode(s, NON_ALPHANUMERIC).to_string()
}

pub fn make_dsn(s: &Settings) -> String {
    format!("postgresql://{}:{}@{}:{}/{}", enc(&s.user), enc(&s.password), s.host, s.port, enc(&s.name))
}

/// Fernet keys are 32 random bytes, url-safe base64 (what `cryptography.fernet.Fernet.generate_key()` makes).
pub fn gen_secret() -> String {
    let mut b = [0u8; 32];
    rand::thread_rng().fill_bytes(&mut b);
    URL_SAFE.encode(b)
}

pub fn quote_ident(s: &str) -> String {
    format!("\"{}\"", s.replace('"', "\"\""))
}

pub fn quote_literal(s: &str) -> String {
    format!("'{}'", s.replace('\'', "''"))
}

pub fn parse_env(text: &str) -> BTreeMap<String, String> {
    let mut m = BTreeMap::new();
    for line in text.lines() {
        let line = line.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        if let Some((k, v)) = line.split_once('=') {
            let k = k.trim().trim_start_matches("export ").trim();
            let mut v = v.trim();
            if v.len() > 1 && (v.starts_with('"') && v.ends_with('"') || v.starts_with('\'') && v.ends_with('\'')) {
                v = &v[1..v.len() - 1];
            }
            m.insert(k.to_string(), v.to_string());
        }
    }
    m
}

pub fn render_env(old: &BTreeMap<String, String>, new: &[(&str, String)]) -> String {
    let mut m = old.clone();
    for (k, v) in new {
        if v.is_empty() {
            m.remove(*k);
        } else {
            m.insert(k.to_string(), v.clone());
        }
    }
    let mut out = String::from("# written by the DQM desktop app; keep a backup of DQM_SECRET_KEY\n");
    for k in MANAGED {
        if let Some(v) = m.get(k) {
            out += &format!("{k}={v}\n");
        }
    }
    for (k, v) in &m {
        if !MANAGED.contains(&k.as_str()) {
            out += &format!("{k}={v}\n");
        }
    }
    out
}

pub fn settings_from_env(e: &BTreeMap<String, String>) -> Settings {
    let mut s = Settings { host: "localhost".into(), port: 5432, user: "dqm".into(), name: "dqm".into(), web_port: 3000, api_port: 8000,
                           private_sources: e.is_empty() || e.get("DQM_ALLOW_PRIVATE_SOURCES").map(|v| v == "1").unwrap_or(false), ..Default::default() };
    s.secret = e.get("DQM_SECRET_KEY").cloned().unwrap_or_default();
    s.verify = e.get("DQM_ALERT_VERIFICATION").map(|v| v != "off").unwrap_or(false);
    if let Some(u) = e.get("DQM_DB_DSN").and_then(|d| url::Url::parse(d).ok()) {
        let dec = |x: &str| percent_decode_str(x).decode_utf8_lossy().to_string();
        s.host = u.host_str().unwrap_or("localhost").to_string();
        s.port = u.port().unwrap_or(5432);
        s.user = dec(u.username());
        s.password = dec(u.password().unwrap_or(""));
        s.name = dec(u.path().trim_start_matches('/'));
    }
    if let Some(p) = e.get("DQM_PUBLIC_URL").and_then(|u| u.rsplit(':').next()).and_then(|p| p.parse().ok()) {
        s.web_port = p;
    }
    s
}

pub fn env_values(s: &Settings) -> Vec<(&'static str, String)> {
    vec![
        ("DQM_DB_DSN", make_dsn(s)),
        ("DQM_SECRET_KEY", s.secret.clone()),
        ("DQM_PUBLIC_URL", format!("http://localhost:{}", s.web_port)),
        ("DQM_ALLOW_PRIVATE_SOURCES", if s.private_sources { "1".into() } else { String::new() }),
        ("DQM_ALERT_VERIFICATION", if s.verify { "on".into() } else { "off".into() }),
    ]
}

/// The repository folder: the nearest parent of `start` holding this project's pyproject.toml.
pub fn find_root(start: &Path) -> Option<PathBuf> {
    start.ancestors().find(|d| d.join("web").join("package.json").exists() && d.join("dqm").join("api.py").exists()).map(|d| d.to_path_buf())
}

/// Program, arguments, and secrets-as-environment for one runner pass. Secrets never go on the command line.
pub fn runner_args(p: &Profile, dry: bool) -> (Vec<String>, Vec<(String, String)>) {
    let mut a: Vec<String> = Vec::new();
    let mut env = vec![("DQM_API_KEY".to_string(), p.key.clone())];
    if p.source == "pg" {
        a.extend(["--pg-table".into(), p.table.clone(), "--row-limit".into(), p.row_limit.max(1000).to_string()]);
        env.push(("DQM_PG_DSN".into(), p.pg_dsn.clone()));
    } else {
        a.push(p.path.clone());
    }
    a.extend(["--server".into(), p.server.clone(), "--dataset".into(), p.dataset.to_string()]);
    if dry {
        a.push("--dry-run".into());
    }
    (a, env)
}

pub fn validate_profile(p: &Profile) -> Option<&'static str> {
    if p.server.trim().is_empty() || p.key.is_empty() {
        return Some("Fill in the server address and the team API key.");
    }
    if p.dataset == 0 {
        return Some("Enter the dataset id from the dashboard.");
    }
    if p.source == "pg" && (p.table.trim().is_empty() || p.pg_dsn.is_empty()) {
        return Some("Enter the connection string and the table.");
    }
    if p.source != "pg" && p.path.trim().is_empty() {
        return Some("Choose a file (type its full path).");
    }
    None
}

pub fn sh_quote(s: &str) -> String {
    format!("'{}'", s.replace('\'', "'\\''"))
}

pub fn cron_line(exe: &str, name: &str, minutes: u32) -> String {
    let step = if minutes < 60 { format!("*/{minutes} * * * *") } else { format!("0 */{} * * *", (minutes / 60).max(1)) };
    format!("{step} {} --run-profile {} {CRON_MARK}{name}", sh_quote(exe), sh_quote(name))
}

/// The crontab with this profile's line replaced (Some) or removed (None); every other line is kept as it was.
pub fn cron_merge(existing: &str, exe: &str, name: &str, minutes: Option<u32>) -> String {
    let tag = format!("{CRON_MARK}{name}");
    let mut keep: Vec<String> = existing.lines().filter(|l| !l.ends_with(&tag)).map(String::from).collect();
    if let Some(m) = minutes {
        keep.push(cron_line(exe, name, m));
    }
    if keep.is_empty() { String::new() } else { keep.join("\n") + "\n" }
}


/// Which Linux package manager to use, from /etc/os-release `ID` and `ID_LIKE`.
pub fn package_manager(os_release: &str) -> Option<&'static str> {
    let e = parse_env(os_release);
    let ids = format!("{} {}", e.get("ID").cloned().unwrap_or_default(), e.get("ID_LIKE").cloned().unwrap_or_default()).to_lowercase();
    let has = |names: &[&str]| ids.split_whitespace().any(|w| names.contains(&w));
    if has(&["debian", "ubuntu"]) { Some("apt") } else if has(&["fedora", "rhel", "centos"]) { Some("dnf") } else if has(&["arch"]) { Some("pacman") } else { None }
}

/// Root shell script for Linux: install `git` or `postgres`, or just (initialise and) start PostgreSQL (`pg-start`).
pub fn linux_script(pm: &str, id: &str) -> Option<String> {
    let init = match pm {
        "pacman" => "[ -f /var/lib/postgres/data/PG_VERSION ] || runuser -u postgres -- initdb -D /var/lib/postgres/data",
        "dnf" => "[ -f /var/lib/pgsql/data/PG_VERSION ] || postgresql-setup --initdb",
        _ => "true",
    };
    let start = "systemctl enable --now postgresql";
    let pkg = |git: bool| -> Option<String> {
        Some(match (pm, git) {
            ("apt", true) => "apt-get update && apt-get install -y git".into(),
            ("apt", false) => "apt-get update && apt-get install -y postgresql".into(),
            ("dnf", true) => "dnf install -y git".into(),
            ("dnf", false) => "dnf install -y postgresql-server postgresql-contrib".into(),
            ("pacman", true) => "pacman -S --noconfirm --needed git".into(),
            ("pacman", false) => "pacman -S --noconfirm --needed postgresql".into(),
            _ => return None,
        })
    };
    match id {
        "git" => pkg(true),
        "postgres" => Some(format!("set -e; {}; {init}; {start}", pkg(false)?)),
        "pg-start" => Some(format!("set -e; {init}; {start}")),
        _ => None,
    }
}

/// SQL piped into `psql` as the PostgreSQL system account: idempotent, password never on a command line.
pub fn system_db_sql(user: &str, password: &str, db: &str) -> String {
    let create_role = quote_literal(&format!("CREATE ROLE {} LOGIN", quote_ident(user)));
    let create_db = quote_literal(&format!("CREATE DATABASE {} OWNER {}", quote_ident(db), quote_ident(user)));
    format!(
        "SELECT {create_role} WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = {}) \\gexec\nALTER ROLE {} WITH LOGIN PASSWORD {};\nSELECT {create_db} WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = {}) \\gexec\n",
        quote_literal(user), quote_ident(user), quote_literal(password), quote_literal(db)
    )
}

/// A multipart/form-data body with one file field, for the upload endpoint.
pub fn multipart(field: &str, filename: &str, data: &[u8]) -> (String, Vec<u8>) {
    let boundary = format!("----dqm{}", gen_secret().replace(['-', '_', '='], ""));
    let mut b = format!("--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{}\"\r\nContent-Type: application/octet-stream\r\n\r\n",
                        filename.replace('"', "")).into_bytes();
    b.extend_from_slice(data);
    b.extend_from_slice(format!("\r\n--{boundary}--\r\n").as_bytes());
    (format!("multipart/form-data; boundary={boundary}"), b)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn secret_is_a_fernet_key() {
        let k = gen_secret();
        assert_eq!(k.len(), 44);
        assert_eq!(URL_SAFE.decode(&k).unwrap().len(), 32);
        assert_ne!(k, gen_secret());
    }

    #[test]
    fn dsn_quotes_and_round_trips() {
        let s = Settings { host: "h".into(), port: 5432, user: "u".into(), password: "p@ss/w:rd '\"".into(), name: "d".into(), ..Default::default() };
        let dsn = make_dsn(&s);
        assert!(dsn.starts_with("postgresql://u:p%40ss%2Fw%3Ard%20%27%22@h:5432/d"));
        let e = parse_env(&render_env(&BTreeMap::new(), &env_values(&s)));
        assert_eq!(settings_from_env(&e).password, s.password);
    }

    #[test]
    fn env_keeps_unmanaged_lines_and_drops_empty() {
        let old = parse_env("DQM_SMTP_HOST=mail.example\nDQM_ALLOW_PRIVATE_SOURCES=1\n# c\n");
        let s = Settings { host: "h".into(), port: 1, user: "u".into(), name: "d".into(), secret: "k=".into(), web_port: 3001, ..Default::default() };
        let t = render_env(&old, &env_values(&s));
        assert!(t.contains("DQM_SMTP_HOST=mail.example") && t.contains("DQM_SECRET_KEY=k=") && t.contains("localhost:3001"));
        assert!(!t.contains("ALLOW_PRIVATE"));
        assert_eq!(settings_from_env(&parse_env(&t)).web_port, 3001);
    }

    #[test]
    fn identifiers_and_literals_are_escaped() {
        assert_eq!(quote_ident("a\"b"), "\"a\"\"b\"");
        assert_eq!(quote_literal("it's"), "'it''s'");
    }

    #[test]
    fn cron_only_touches_its_own_line() {
        let base = "0 1 * * * backup.sh\n";
        let a = cron_merge(base, "/bin/dqm", "orders", Some(15));
        assert!(a.starts_with(base) && a.contains("*/15 * * * *") && a.matches("dqm-runner:orders").count() == 1);
        let b = cron_merge(&a, "/bin/dqm", "orders", Some(60));
        assert!(b.matches("dqm-runner:orders").count() == 1 && b.contains("0 */1 * * *"));
        assert_eq!(cron_merge(&b, "/bin/dqm", "orders", None), base);
        assert!(cron_line("/a b/dqm", "it's", 5).contains("'it'\\''s'"));
    }

    #[test]
    fn runner_keeps_secrets_off_argv() {
        let p = Profile { server: "http://s".into(), key: "SECRETKEY".into(), dataset: 3, source: "pg".into(), table: "public.t".into(),
                          pg_dsn: "postgresql://u:PWD@h/d".into(), row_limit: 500, ..Default::default() };
        let (a, env) = runner_args(&p, true);
        let joined = a.join(" ");
        assert!(!joined.contains("SECRETKEY") && !joined.contains("PWD") && joined.contains("--dry-run"));
        assert!(env.iter().any(|(k, v)| k == "DQM_API_KEY" && v == "SECRETKEY"));
        assert_eq!(validate_profile(&p), None);
        assert!(validate_profile(&Profile::default()).is_some());
    }

    #[test]
    fn package_manager_and_scripts() {
        assert_eq!(package_manager("ID=ubuntu\nID_LIKE=debian"), Some("apt"));
        assert_eq!(package_manager("ID=cachyos\nID_LIKE=\"arch\""), Some("pacman"));
        assert_eq!(package_manager("ID=fedora"), Some("dnf"));
        assert_eq!(package_manager("ID=nixos"), None);
        let s = linux_script("pacman", "postgres").unwrap();
        assert!(s.contains("pacman -S") && s.contains("initdb") && s.contains("systemctl enable --now postgresql"));
        assert!(linux_script("apt", "pg-start").unwrap().ends_with("systemctl enable --now postgresql"));
        assert!(linux_script("apt", "uv").is_none());
    }

    #[test]
    fn system_sql_escapes_and_is_idempotent() {
        let q = system_db_sql("u\"x", "pa'ss", "d");
        assert!(q.contains("ALTER ROLE \"u\"\"x\" WITH LOGIN PASSWORD 'pa''ss';") && q.matches("gexec").count() == 2);
        assert!(q.contains("WHERE NOT EXISTS"));
    }

    #[test]
    fn multipart_wraps_the_file() {
        let (ct, b) = multipart("file", "a\"b.csv", b"x,y\n1,2\n");
        let boundary = ct.split("boundary=").nth(1).unwrap();
        let t = String::from_utf8(b).unwrap();
        assert!(t.starts_with(&format!("--{boundary}\r\n")) && t.contains("filename=\"ab.csv\"") && t.contains("x,y\n1,2\n") && t.ends_with(&format!("--{boundary}--\r\n")));
    }
}
