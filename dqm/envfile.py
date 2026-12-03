"""Read settings from a `.env` file in the folder you run from, so they only need to be written down once.
Real environment variables win over the file. Only the API, worker and dqm-admin call this (never the sandboxed child)."""
import os


def load(path=".env"):
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip().removeprefix("export ").strip(), v.strip()
        if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        os.environ.setdefault(k, v)
