"""Southern Harvest factory floor: the original floor UI, fed from the Snowflake EVENTS table (read-only)."""

import hashlib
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
JIRA = "https://snowflakecomputing.atlassian.net/browse/"
CACHE_SECONDS = 4
ACTIVE_SECS = 180
SHIPPED_WINDOW = 7 * 86400

STATIONS = [
    {"id": "sourced", "bot": "crew-scout", "name": "Sourced", "who": "Scout", "desc": "Adoption opportunities waiting for Triage"},
    {"id": "groom", "bot": None, "name": "Needs your answer", "who": "You", "desc": "Blocked on a question for a person"},
    {"id": "ready", "bot": "dispatcher", "name": "Ready", "who": "Dispatcher", "desc": "Waiting to start"},
    {"id": "brief", "bot": "crew-triage", "name": "Brief", "who": "Triage", "desc": "Criteria and plan"},
    {"id": "code", "bot": "crew-coder", "name": "Code", "who": "Coder", "desc": "Writes the SQL and YAML"},
    {"id": "review", "bot": "reviewer", "name": "Review", "who": "Reviewer", "desc": "Diff review"},
    {"id": "verify", "bot": "crew-verifier", "name": "Verify", "who": "Verifier", "desc": "Checks in DEV and TEST"},
    {"id": "pr", "bot": "crew-pr-bot", "name": "PR", "who": "PR Bot", "desc": "PR, checks, ready"},
    {"id": "dock", "bot": None, "name": "Shipping dock", "who": "People", "desc": "PR ready: waiting on human review and merge"},
    {"id": "shipped", "bot": None, "name": "Shipped", "who": "", "desc": "Applied to PROD in the last 7 days"},
]
OWNER_STATION = {"crew-scout": "sourced", "dispatcher": "ready", "crew-triage": "brief", "crew-coder": "code",
                 "reviewer": "review", "crew-reviewer": "review", "crew-verifier": "verify", "crew-pr-bot": "pr",
                 "crew-customer-service": "pr", "field-engineer": "dock"}
TICKETS = {
    "SLS-19": "Act 1: Platform foundation (blueprints)",
    "SLS-20": "Act 2: Migrate data from Azure",
    "SLS-18": "Act 3: Marketplace weather data",
    "SLS-17": "Act 4: Cortex agent for cold-chain risk",
}
BOTS = json.loads((ROOT / "bots.json").read_text())

_lock = threading.Lock()
_cache = {"at": 0.0, "snap": None, "hash": None, "version": 0}


def epoch(ts):
    try:
        return ts.timestamp()
    except AttributeError:
        return time.mktime(time.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S"))


def station_of(owner, status):
    s = (status or "").lower()
    if s == "done":
        return "shipped"
    if s == "blocked":
        return "groom"
    if s in ("awaiting-merge", "awaiting-review") or (owner or "").lower() in ("human", "you", "people", "user"):
        return "dock"
    return OWNER_STATION.get((owner or "").lower(), "ready")


def read_rows():
    with owner_connection() as conn, conn.cursor(snowflake.connector.DictCursor) as cur:
        cur.execute(f"SELECT TICKET, ACT, OWNER_BOT, STATUS, ENV, MESSAGE, EVENT_TS FROM {DB_SCHEMA}.STATE ORDER BY TICKET")
        state = cur.fetchall()
        cur.execute(f"SELECT EVENT_TS, TICKET, FROM_BOT, TO_BOT, STATUS FROM {DB_SCHEMA}.EVENTS ORDER BY EVENT_TS DESC LIMIT 400")
        events = cur.fetchall()
    return state, events


def build_snapshot():
    now = time.time()
    state, events = read_rows()
    items = []
    for r in state:
        t = r["TICKET"]
        touched = epoch(r["EVENT_TS"])
        station = station_of(r["OWNER_BOT"], r["STATUS"])
        if station == "shipped" and now - touched > SHIPPED_WINDOW:
            continue
        status = (r["STATUS"] or "").lower()
        waiting = [{"id": t, "ask": r["MESSAGE"] or "Needs an answer", "default": None, "needsUser": True}] if status == "blocked" else []
        items.append({"id": t, "title": TICKETS.get(t) or r["ACT"] or t, "url": JIRA + t, "source": "jira",
                      "station": station, "phase": station, "worker": r["OWNER_BOT"], "summary": r["MESSAGE"],
                      "env": (r["ENV"] or "").lower() or None, "since": touched, "touched": touched,
                      "active": station not in ("shipped", "dock") and now - touched < ACTIVE_SECS, "idle": False,
                      "waiting": waiting, "rework": 0, "jira": r["STATUS"], "merged": station == "shipped"})
    items.sort(key=lambda x: -x["touched"])
    # moves: a ticket changing station, oldest to newest, then newest first
    last, moves = {}, []
    for e in sorted(events, key=lambda e: epoch(e["EVENT_TS"])):
        st = station_of(e["TO_BOT"], e["STATUS"])
        if last.get(e["TICKET"]) != st:
            moves.append({"at": epoch(e["EVENT_TS"]), "id": e["TICKET"], "from": last.get(e["TICKET"]), "to": st})
        last[e["TICKET"]] = st
    moves.reverse()
    return {"stations": STATIONS, "bots": BOTS, "mode": "remote", "sent": {}, "busyBots": {}, "activity": [],
            "items": items, "moves": moves[:40], "counts": {"candidates": 0, "unscreened": 0, "rejected": 0, "filed": 0},
            "toScreen": [], "setup": {}, "at": now, "receivedAt": now, "stale": False}


def current():
    """The newest snapshot, refreshed at most every CACHE_SECONDS. Returns (snapshot, version)."""
    with _lock:
        if _cache["snap"] is None or time.time() - _cache["at"] > CACHE_SECONDS:
            snap = build_snapshot()
            key = hashlib.sha1(json.dumps({k: v for k, v in snap.items() if k not in ("at", "receivedAt")},
                                          sort_keys=True, default=str).encode()).hexdigest()
            if key != _cache["hash"]:
                _cache["version"] += 1
            _cache.update(at=time.time(), snap=snap, hash=key)
        return _cache["snap"], _cache["version"]


ASSETS = {"/favicon.svg": ("favicon.svg", "image/svg+xml"), "/avatar-worker.js": ("avatar-worker.js", "text/javascript")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(fmt % args, flush=True)

    def send(self, code, body, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def err(self, e):
        print("floor read failed:", repr(e), flush=True)
        msg = "The events table is missing or not readable by the app." if getattr(e, "errno", None) == 2003 else "Could not read the events table."
        return json.dumps({"error": msg}).encode()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self.send(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path in ASSETS:
            name, ctype = ASSETS[path]
            return self.send(200, (ROOT / name).read_bytes(), ctype)
        if path == "/healthz":
            return self.send(200, b"ok", "text/plain")
        if path == "/api/mode":
            return self.send(200, json.dumps({"mode": "remote"}).encode(), "application/json")
        if path == "/api/state":
            try:
                return self.send(200, json.dumps(current()[0], default=str).encode(), "application/json")
            except snowflake.connector.errors.Error as e:
                return self.send(503, self.err(e), "application/json")
        if path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen = -1
            try:
                self.wfile.write(b"retry: 15000\n\n")
                while True:
                    try:
                        snap, ver = current()
                    except snowflake.connector.errors.Error as e:
                        self.err(e)
                        snap, ver = None, seen
                    if snap is not None and ver != seen:
                        seen = ver
                        self.wfile.write(f"data: {json.dumps(snap, default=str)}\n\n".encode())
                    else:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
                    time.sleep(5)
            except (BrokenPipeError, ConnectionResetError):
                return
        self.send(404, json.dumps({"error": "not found"}).encode(), "application/json")


if __name__ == "__main__":
    port = int(os.environ.get("PORT") or "8080")
    print(f"floor on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
