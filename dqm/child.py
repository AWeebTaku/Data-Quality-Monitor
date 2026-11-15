"""Child process for isolated.py: reads a JSON job on stdin, analyzes one file, prints JSON. Holds no secrets."""
import json, sys
from .core import CheckError, check, load

job = json.load(sys.stdin)
try:
    prof, issues = check(load(job["path"]), job["history"], job["key"], job["ts_col"], job["max_age_hours"], job["rules"])
    print(json.dumps({"profile": prof, "issues": issues}))
except CheckError as e:
    print(json.dumps({"error": str(e)}))
except Exception as e:
    print(json.dumps({"error": f"could not read the file ({type(e).__name__})"}))
