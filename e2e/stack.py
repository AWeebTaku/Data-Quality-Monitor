"""Browser end-to-end test. Starts a throwaway PostgreSQL + API (8011) + built dashboard (3011), seeds datasets, runs flow.mjs
in headless Chrome, tears everything down. Needs Chrome (CHROME=/path, default /usr/bin/google-chrome-stable) and `npm install` in e2e/.
Run from the project root after `cd web && npm run build`:  uv run python e2e/stack.py   (screenshots land in e2e/shots)"""
import os, pathlib, sys, tempfile, subprocess, time, re, json, io, urllib.request
import pgserver, psycopg
ROOT = pathlib.Path(__file__).resolve().parent.parent
from cryptography.fernet import Fernet
data_dir = tempfile.mkdtemp(); srv = pgserver.get_server(data_dir); dsn = srv.get_uri()
os.environ.update(DQM_DB_DSN=dsn, DQM_SECRET_KEY=Fernet.generate_key().decode(), DQM_API="http://localhost:8011",
                  DQM_ALLOW_PRIVATE_SOURCES="1", DQM_TRUST_FORWARDED="1", DQM_PUBLIC_URL="http://localhost:3011", DQM_SMTP_HOST="127.0.0.1", DQM_SMTP_PORT="2525", MAILBOX=str(pathlib.Path(tempfile.mkdtemp()) / "mail.jsonl"), DQM_RATE_PER_MIN="100000", DQM_HEAVY_PER_MIN="100000", DQM_AUTH_FAIL_PER_MIN="100000")
# A tiny SMTP sink: accepts every message and appends it to MAILBOX as one JSON line, so the browser test can follow real email links.
import asyncio, email as emaillib, threading
def sink():
    async def handle(r, w):
        w.write(b"220 sink\r\n"); rcpt = []
        while line := await r.readline():
            cmd = line.decode().upper()
            if cmd.startswith("RCPT"): rcpt.append(line.decode().split("<")[1].split(">")[0])
            if cmd.startswith("DATA"):
                w.write(b"354 go\r\n"); data = b""
                while not data.endswith(b"\r\n.\r\n"): data += await r.readline()
                m = emaillib.message_from_bytes(data[:-5]); body = m.get_payload(decode=True).decode()
                open(os.environ["MAILBOX"], "a").write(json.dumps({"to": rcpt[-1], "subject": m["Subject"], "body": body}) + "\n")
                w.write(b"250 ok\r\n"); continue
            w.write(b"221 bye\r\n" if cmd.startswith("QUIT") else b"250 ok\r\n")
            if cmd.startswith("QUIT"): break
        w.close()
    async def main(): await (await asyncio.start_server(handle, "127.0.0.1", 2525)).serve_forever()
    asyncio.run(main())
threading.Thread(target=sink, daemon=True).start()
key = re.search(r"dqm_\S+", subprocess.run(["uv","run","dqm-admin","create-team","acme analytics"], capture_output=True, text=True).stdout).group()
key2 = re.search(r"dqm_\S+", subprocess.run(["uv","run","dqm-admin","create-team","empty team"], capture_output=True, text=True).stdout).group()
api = subprocess.Popen(["uv","run","uvicorn","dqm.api:app","--port","8011","--log-level","warning"])
web = subprocess.Popen(["npx","next","start","-p","3011"], cwd=str(ROOT / "web"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try: urllib.request.urlopen("http://localhost:8011/docs"); urllib.request.urlopen("http://localhost:3011/login"); break
    except Exception: time.sleep(1)
H = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
def req(m, p, b=None):
    r = urllib.request.Request("http://localhost:8011"+p, json.dumps(b).encode() if b is not None else None, H, method=m)
    try: return json.load(urllib.request.urlopen(r))
    except Exception as e: return None
def up(ds, csv):
    b = "XB"; body = f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="x.csv"\r\n\r\n{csv}\r\n--{b}--\r\n'.encode()
    urllib.request.urlopen(urllib.request.Request(f"http://localhost:8011/datasets/{ds}/upload", body, {"Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={b}"}))
import random; random.seed(3)
def csv(n, nulls=0.03, bump=0): return "order_id,amount,region\n" + "".join(f"{i},{'' if random.random()<nulls else round(random.gauss(80+bump,15),2)},{random.choice(['north','south','east'])}\n" for i in range(n))
a = req("POST","/datasets",{"name":"orders-daily","alert_email":"data@acme.test","key":["order_id"],"rules":[{"col":"amount","min":0,"max":500}]})["id"]
for i in range(6): up(a, csv(900+random.randint(-40,40), 0.03))
up(a, csv(610, 0.18, 30))
c = req("POST","/datasets",{"name":"clean-feed"})["id"]
for i in range(5): up(c, csv(500+random.randint(-20,20)))
req("POST","/datasets",{"name":"customers-pg","pg_dsn":dsn,"pg_table":"public.customers","alert_email":"data@acme.test"}); req("POST","/datasets/3/run")
o = req("POST","/datasets",{"name":"nightly-export","alert_email":"data@acme.test","expect_every_minutes":10})["id"]
psycopg.connect(dsn, autocommit=True).execute("UPDATE datasets SET created_at = now() - interval '3 hours' WHERE id=%s", (o,))
with psycopg.connect(dsn, autocommit=True) as pc:
    pc.execute("CREATE TABLE big (id int, note text)"); pc.execute("INSERT INTO big SELECT i, 'row ' || i FROM generate_series(1, 30000) i"); pc.execute("ANALYZE big")
b = req("POST","/datasets",{"name":"big-orders","pg_dsn":dsn,"pg_table":"big","row_limit":2000})["id"]; req("POST", f"/datasets/{b}/run")
req("POST","/datasets",{"name":"weekly-finance-reconciliation-with-a-very-long-name-to-test-wrapping"})
env = {**os.environ, "KEY": key, "KEY2": key2, "BASE": "http://localhost:3011", "SHOTS": str(ROOT / "e2e" / "shots")}
os.makedirs(env["SHOTS"], exist_ok=True)
rc = 1
try: rc = subprocess.run(["node", sys.argv[1] if len(sys.argv) > 1 else "flow.mjs"], env=env, cwd=str(ROOT / "e2e")).returncode
finally: api.terminate(); web.terminate(); srv.cleanup(); __import__("shutil").rmtree(data_dir, ignore_errors=True)
sys.exit(rc)
