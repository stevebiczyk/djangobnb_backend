"""One HTTPS check per invocation. Exit nonzero for the supervising job."""
import json
import os
import sys
import time
from datetime import datetime, timezone

import requests

web = os.environ["FRONTEND_URL"].rstrip("/")
api = os.environ["WEBSITE_URL"].rstrip("/")
if not all(url.startswith("https://") for url in (web, api)):
    raise SystemExit("Only HTTPS origins are supported")
checks = {"web": web + "/", "ready": api + "/health/ready/",
          "search": web + "/api/properties/?page_size=1"}
result = {}
for name, url in checks.items():
    start = time.perf_counter()
    try:
        response = requests.get(url, timeout=10, allow_redirects=False)
        ok = response.status_code == 200
        if ok and name == "ready":
            ok = response.json().get("status") == "ready"
        elif ok and name == "search":
            ok = isinstance(response.json().get("data"), list)
        elif ok:
            ok = "Django BnB" in response.text
    except (requests.RequestException, ValueError, AttributeError):
        ok = False
    result[name] = dict(ok=ok, ms=round(1000*(time.perf_counter()-start)))
print(json.dumps({"utc": datetime.now(timezone.utc).isoformat(), "checks": result}))
sys.exit(0 if all(c["ok"] for c in result.values()) else 1)
