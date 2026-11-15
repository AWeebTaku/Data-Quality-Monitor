"""Dashboard against an API that accepts connections and never answers. Run from the project root after `cd web && npm run build`:
   uv run python e2e/stall.py"""
import os, pathlib, socket, subprocess, sys, threading, time
ROOT = pathlib.Path(__file__).resolve().parent.parent
hole = socket.socket(); hole.bind(("127.0.0.1", 0)); hole.listen(50); held = []
threading.Thread(target=lambda: [held.append(hole.accept()[0]) for _ in iter(int, 1)], daemon=True).start()   # accept, then say nothing
env = {**os.environ, "DQM_API": f"http://127.0.0.1:{hole.getsockname()[1]}", "DQM_API_TIMEOUT_MS": "1500"}
web = subprocess.Popen(["npx", "next", "start", "-p", "3015"], cwd=ROOT / "web", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try: socket.create_connection(("127.0.0.1", 3015), 1).close(); break
        except OSError: time.sleep(0.5)
    sys.exit(subprocess.run(["node", "stall.mjs"], cwd=ROOT / "e2e", env={**env, "BASE": "http://localhost:3015"}).returncode)
finally:
    web.terminate()
