"""Team and key management (run on the server, needs DQM_DB_DSN):
  dqm-admin create-team NAME   prints the team's API key once (only its hash is stored)
  dqm-admin rotate-key NAME    issues a new key; the old one stops working immediately
  dqm-admin delete-team NAME   removes the team, its datasets and their runs (asks to confirm)
  dqm-admin list-teams         names and dataset counts (never keys)"""
import secrets, sys
try:
    from .api import db, init_schema, key_hash
except ModuleNotFoundError as e:  # a lean install (pip install dqm) has no web stack
    raise SystemExit(f"{e}. This command needs the server extra: pip install 'dqm[server]'") from None


def _new_key() -> str:
    return "dqm_" + secrets.token_urlsafe(32)


def create_team(name: str) -> str:
    key = _new_key()
    init_schema()
    with db() as c:
        c.execute("INSERT INTO teams (name, key_hash) VALUES (%s, %s)", (name, key_hash(key)))
    return key


def rotate_key(name: str) -> str | None:
    key = _new_key()
    with db() as c:
        row = c.execute("UPDATE teams SET key_hash=%s WHERE name=%s RETURNING id", (key_hash(key), name)).fetchone()
    return key if row else None


def delete_team(name: str) -> bool:
    with db() as c:
        return c.execute("DELETE FROM teams WHERE name=%s RETURNING id", (name,)).fetchone() is not None  # datasets/runs cascade


def list_teams() -> list[tuple[str, int]]:
    with db() as c:
        return [(r["name"], r["n"]) for r in c.execute(
            "SELECT t.name, count(d.id) AS n FROM teams t LEFT JOIN datasets d ON d.team_id=t.id GROUP BY t.id ORDER BY t.id")]


def main():
    a = sys.argv[1:]
    if a == ["list-teams"]:
        for name, n in list_teams():
            print(f"{name}\t{n} dataset{'s' if n != 1 else ''}")
    elif len(a) == 2 and a[0] == "create-team":
        print(f"API key for team '{a[1]}' (shown once, save it):\n{create_team(a[1])}")
    elif len(a) == 2 and a[0] == "rotate-key":
        key = rotate_key(a[1])
        print(f"No team named '{a[1]}'." if key is None else f"New API key for '{a[1]}' (shown once). The old key no longer works:\n{key}")
        sys.exit(0 if key else 1)
    elif len(a) == 2 and a[0] == "delete-team":
        if input(f"Delete team '{a[1]}' and ALL its datasets and runs? Type the team name to confirm: ") != a[1]:
            sys.exit("Not confirmed; nothing deleted.")
        ok = delete_team(a[1])
        print("Deleted." if ok else f"No team named '{a[1]}'.")
        sys.exit(0 if ok else 1)
    else:
        sys.exit(__doc__)
