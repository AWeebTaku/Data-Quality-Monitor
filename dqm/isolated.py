"""Analyze an untrusted upload in a child process with a hard memory and CPU ceiling.

A small file can expand enormously when parsed (a 1 KB Parquet file can hold 100 MB of repeated text, and the footer only reports
the compressed size), and parsers can crash on malformed input. In-process that takes the whole API down for every team. Here only
the child dies, and the caller gets a normal error. The child gets no environment (no database address, no secret key).
The hard memory and CPU ceilings are Linux-only (the `resource` module and RLIMIT_DATA); on macOS and Windows the child still isolates
crashes and is stopped after a wall-clock timeout, but a memory bomb is not capped there, so run the hosted service on Linux (or Docker /
WSL2) for the full protection. DQM_ISOLATE_UPLOADS=0 analyzes in-process instead (tests, trusted single-user installs)."""
import json, logging, os, subprocess, sys
from . import limits
from .core import CheckError, check, load

try:
    import resource  # Linux/macOS only; absent on Windows
except ImportError:
    resource = None

log = logging.getLogger("dqm.isolated")
_warned = False


def run(path: str, history: list, key, ts_col, max_age_hours, rules) -> tuple[dict, list]:
    if os.environ.get("DQM_ISOLATE_UPLOADS") == "0":
        try:
            df = load(path)
        except CheckError:
            raise
        except Exception as e:  # same message the child gives
            raise CheckError(f"could not read the file ({type(e).__name__})") from None
        return check(df, history, key, ts_col, max_age_hours, rules)
    global _warned
    mem, cpu = int(limits.env("DQM_CHILD_MEM_MB", 1024)) * 2**20, int(limits.env("DQM_CHILD_CPU_S", 60))
    capped = sys.platform == "linux" and resource is not None  # RLIMIT_DATA is not enforced on macOS, and Windows has no preexec_fn
    if not capped and not _warned:
        _warned = True
        log.warning("uploads are analyzed in a child process, but without a memory ceiling on this operating system; run the service on Linux for that")

    def ceilings():
        resource.setrlimit(resource.RLIMIT_DATA, (mem, mem))  # heap + anonymous mappings (not the address space polars reserves)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
        os.setsid()

    env = {"PATH": os.environ.get("PATH", "")}
    if os.name == "nt" and os.environ.get("SYSTEMROOT"):
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]  # Python on Windows will not start without it

    job = json.dumps({"path": path, "history": history, "key": key, "ts_col": ts_col, "max_age_hours": max_age_hours, "rules": rules})
    try:
        p = subprocess.run([sys.executable, "-I", "-m", "dqm.child"], input=job, capture_output=True, text=True,
                           timeout=cpu + 10, preexec_fn=ceilings if capped else None, env=env, cwd=os.path.abspath(os.sep))
    except subprocess.TimeoutExpired:
        raise CheckError("analyzing this file took too long") from None
    if p.returncode != 0 or not p.stdout.strip():  # killed by the memory/CPU ceiling, or crashed
        raise CheckError("this file is too large or too complex to analyze within the service's limits" + (f" ({int(mem / 2**20)} MB of memory, {cpu} s)" if capped else ""))
    out = json.loads(p.stdout)
    if "error" in out:
        raise CheckError(out["error"])
    return out["profile"], out["issues"]
