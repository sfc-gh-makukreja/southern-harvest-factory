"""Southern Harvest factory floor: serves the page and /api/state from the EVENTS table."""

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".python_packages"))
sys.path.insert(0, str(ROOT))

import snowflake.connector  # noqa: E402
from snowflake_access import owner_connection  # noqa: E402

DB_SCHEMA = "SOUTHERN_HARVEST_OPS.FLOOR"
CACHE_SECONDS = 3
_lock = threading.Lock()
_cache = {"at": 0.0, "body": None}


def read_state():
    with owner_connection() as conn, conn.cursor(snowflake.connector.DictCursor) as cur:
        cur.execute(f"SELECT TICKET, ACT, OWNER_BOT, STATUS, ENV, MESSAGE, EVENT_TS FROM {DB_SCHEMA}.STATE ORDER BY TICKET")
        tickets = cur.fetchall()
        cur.execute(f"SELECT EVENT_TS, TICKET, ACT, FROM_BOT, TO_BOT, STATUS, ENV, MESSAGE FROM {DB_SCHEMA}.EVENTS ORDER BY EVENT_TS DESC LIMIT 40")
        events = cur.fetchall()
    return {"tickets": tickets, "events": events, "read_at": time.time()}


def state_body():
    with _lock:
        if _cache["body"] is None or time.time() - _cache["at"] > CACHE_SECONDS:
            _cache["body"] = json.dumps(read_state(), default=str).encode()
            _cache["at"] = time.time()
        return _cache["body"]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(fmt % args, flush=True)

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self.send(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/healthz":
            return self.send(200, b"ok", "text/plain")
        if path == "/api/state":
            try:
                return self.send(200, state_body(), "application/json")
            except snowflake.connector.errors.Error as e:
                print("state query failed:", repr(e), flush=True)
                msg = "The events table is missing or not readable by the app." if getattr(e, "errno", None) == 2003 else "Could not read the events table."
                return self.send(503, json.dumps({"error": msg}).encode(), "application/json")
        self.send(404, b"not found", "text/plain")


if __name__ == "__main__":
    port = int(os.environ.get("PORT") or "8080")
    print(f"floor on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
