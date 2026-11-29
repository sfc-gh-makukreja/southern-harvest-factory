#!/usr/bin/env python3
"""CoWork Software Factory: a live view of every item moving through the SnowBots crew.

Reads only local files (nothing is written outside factory/):
  scout/cards/SCOUT-*.json   sourced, not groomed yet
  queue/<ID>/card.json       Triage's verdict (ready, needs-answer, rejected, filed, picked)
  queue/queue.json           intake index (titles, Jira URLs, unscreened count)
  tmp-<ID>/state.json        the crew's phase and owner for a ticket in flight
  queue/dispatch.json        what the Dispatcher started, and Jira status (DONE = merged)

Serves http://localhost:8790/ ; /api/state is the snapshot, /events is a Server-Sent Events stream
that pushes a new snapshot whenever anything changes (polled every 2 s). Station moves are logged
to factory/events.jsonl so the "recent moves" feed survives restarts.
"""
import datetime
import glob
import secrets
import shutil
import subprocess
import tempfile
import urllib.parse
import hashlib
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(HOME, "factory")
ASSETS = os.path.dirname(os.path.abspath(__file__))  # page files sit next to server.py (when deployed remotely there is no factory/ folder)
EVENTS = os.path.join(HERE, "events.jsonl")
LAST = os.path.join(HERE, "last-stations.json")
PORT = int(os.environ.get("FACTORY_PORT") or os.environ.get("PORT") or "8790")  # PORT: set by Snowflake App Runtime
# "local" (default, on your Mac): you can answer the crew from the page. Anything else (a deployed copy): read-only,
# and the send endpoints don't exist.
MODE = os.environ.get("FACTORY_MODE", "local")
# "remote" (a remote copy) computes nothing: it serves the snapshot your Mac publishes (factory/publish.py),
# either as a file on a mounted stage (FACTORY_SNAPSHOT) or POSTed to /api/publish by FACTORY_PUBLISHER (or with FACTORY_PUBLISH_SECRET).
REMOTE = MODE == "remote"
BIND = os.environ.get("FACTORY_HOST", "127.0.0.1")
SNAPSHOT_FILE = os.environ.get("FACTORY_SNAPSHOT", "")
PUBLISH_SECRET = os.environ.get("FACTORY_PUBLISH_SECRET", "")
# On Snowflake, the ingress sets Sf-Context-Current-User (clients can't forge it): only this user may publish.
PUBLISHER = os.environ.get("FACTORY_PUBLISHER", "").upper()
# Multi-tenant (phase 1 of SLS-nn; only the SPCS service sets it): every signed-in user publishes and sees their
# own floor, stored in the Factory's Postgres (tenancy.py). A viewer with no floor yet sees FACTORY_FEATURED's.
MULTI = REMOTE and os.environ.get("FACTORY_MULTI_TENANT") == "1"
FEATURED = (os.environ.get("FACTORY_FEATURED") or PUBLISHER).upper()
TENANT_RE = re.compile(r"[A-Z0-9_.@-]{1,64}")
TEST_TENANT_RE = re.compile(r"TEST_[A-Z0-9_]{1,30}")  # the publisher may publish test floors under these names
CLAIM_KEY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")  # a Jira key or another work item id
STALE_SECS = 120  # no new snapshot from the Mac for this long: the page says the feed is paused
TOKEN = secrets.token_urlsafe(24)
SENT_LOG = os.path.join(HERE, "sent.jsonl")
BRIDGE = os.path.join(HERE, "snowbots-bridge.mjs")

STATIONS = [
    {"id": "sourced", "bot": "crew-scout", "name": "Sourced", "who": "Scout", "desc": "Scout cards waiting for Triage"},
    {"id": "groom", "bot": None,  "name": "Needs your answer", "who": "You", "desc": "Groomed, blocked on a product question"},
    {"id": "ready", "bot": "dispatcher", "name": "Ready", "who": "Dispatcher", "desc": "Waiting to start"},
    {"id": "brief", "bot": "crew-triage", "name": "Brief", "who": "Triage", "desc": "Criteria and repro"},
    {"id": "code", "bot": "crew-coder", "name": "Code", "who": "Coder", "desc": "Patch and unit tests"},
    {"id": "review", "bot": "reviewer", "name": "Review", "who": "Reviewer", "desc": "Diff review"},
    {"id": "verify", "bot": "crew-verifier", "name": "Verify", "who": "Verifier", "desc": "Tests in DEV and TEST"},
    {"id": "pr", "bot": "crew-pr-bot", "name": "PR", "who": "PR Bot", "desc": "PR, CI, ready"},
    {"id": "dock", "bot": None, "name": "Shipping dock", "who": "People", "desc": "PR ready: waiting on human review and merge"},
    {"id": "shipped", "bot": None, "name": "Shipped", "who": "", "desc": "Merged in the last 7 days"},
]
PHASE_TO_STATION = {"brief": "brief", "code": "code", "review": "review", "verify": "verify", "pr": "pr",
                    "done": "dock", "done-pending-user": "dock"}
OWNER_STATION = {"crew-triage": "brief", "crew-coder": "code", "reviewer": "review", "crew-reviewer": "review",
                 "crew-verifier": "verify", "crew-pr-bot": "pr"}
ACTIVE_SECS = 180          # files touched this recently = a bot is working on it now
SHIPPED_WINDOW = 7 * 86400  # Shipped shows the last week
IDLE_SECS = 3 * 86400       # in-flight items untouched this long are marked idle


def load(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def newest_mtime(folder):
    best = 0
    try:
        with os.scandir(folder) as it:
            for e in it:
                if e.is_file(follow_symlinks=False):
                    best = max(best, e.stat().st_mtime)
    except OSError:
        pass
    return best


def pr_number(url):
    m = re.search(r"/pull/(\d+)", url or "")
    return int(m.group(1)) if m else None


# ---------- PR state from GitHub (one GraphQL call every 5 min) ----------
PR_CACHE = os.path.join(HERE, "pr-state.json")
PR_REFRESH_SECS = 300
pr_state = load(PR_CACHE, {}) or {}  # "owner/repo#N" -> {state, mergedAt, isDraft, reviewDecision, checkedAt}


def pr_key(url):
    m = re.search(r"github\.com/([^/]+/[^/]+)/pull/(\d+)", url or "")
    return f"{m.group(1)}#{m.group(2)}" if m else None


KEEPER_LEDGER = os.path.join(HOME, "queue", "pr-keeper.json")
REVERIFY_WAIT_H = 3  # bin/pr-keeper: the keeper waits this long for a re-check, then resumes  # bin/pr-keeper's ledger (Customer Service's keeper pass)
KEEPER_REPO = "sfc-gh-makukreja/southern-harvest-platform"
SERVICE_WINDOW = 7 * 86400
# A stopped keeper run whose summary says a tool or the branch got in the way is the bot's problem, not a decision.
BOT_SIDE = re.compile(r"denied|couldn.t (read|diagnose)|could not read|unreadable|permission|not a fast-forward|rewritten|"
                      r"no result|timed out|was refused", re.I)


def keeper_service(now, items):
    """The Customer service desk: Customer Service's keeper pass. A "call" is one keeper fix run on a PR that came back with
    red CI, a conflict or review comments. A run counts as finished as soon as its result.json is written, not only
    when the next keeper pass (every 10 min) collects it."""
    L = load(KEEPER_LEDGER, {}) or {}
    by_pr = {it.get("prNumber"): it for it in items.values() if it.get("prNumber")}
    calls, flagged, tracked, decisions, stuck = [], 0, 0, [], []
    for n, e in (L.get("prs") or {}).items():
        gh = pr_state.get(f"{KEEPER_REPO}#{n}") or {}
        if gh.get("state") in ("MERGED", "CLOSED"):
            continue
        tracked += 1
        it = by_pr.get(int(n)) if str(n).isdigit() else None
        title = (it or {}).get("title") or gh.get("title")
        url = f"https://github.com/{KEEPER_REPO}/pull/{n}"
        if not e.get("paused"):
            # Only flagged comments are questions for the user; "fix-failed" ones belong to a run listed below.
            for cid, c in (e.get("comments") or {}).items():
                if c.get("action") == "flagged":
                    decisions.append({"pr": int(n), "title": title, "kind": "review comment", "id": cid, "ref": cid, "why": c.get("why") or "", "at": c.get("at"), "url": url})
            # A stopped run counts once, and only if no later run on the PR did the same kind of work.
            last = {}
            for r in e.get("runs") or []:
                for k in r.get("kinds") or []:
                    last[k.split(" ")[0]] = r
            for r in {id(r): r for r in last.values()}.values():
                if r.get("done") and r.get("outcome") == "blocked" and not r.get("answered"):
                    row = {"pr": int(n), "title": title, "kind": ", ".join(r.get("kinds") or []), "ref": f"run:{int(r.get('startedAt') or 0)}",
                           "why": (r.get("summary") or "")[:600],
                           "at": r.get("finishedAt") or r.get("startedAt"), "url": url}
                    (stuck if BOT_SIDE.search(r.get("summary") or "") else decisions).append(row)
        flagged = len(decisions)
        runs = e.get("runs") or []
        for ri, r in enumerate(runs):
            started = r.get("startedAt") or 0
            kinds0 = {k.split(" ")[0] for k in r.get("kinds") or []}
            retried = any(kinds0 & {k.split(" ")[0] for k in x.get("kinds") or []} for x in runs[ri + 1:])
            done, outcome, summary, finished = bool(r.get("done")), r.get("outcome"), r.get("summary"), r.get("finishedAt")
            if not done:
                res_p = os.path.join(HOME, f"tmp-{r.get('ticket')}", "code", "result.json")
                try:
                    if os.path.getmtime(res_p) > started:
                        res = load(res_p, {}) or {}
                        done, finished = True, os.path.getmtime(res_p)
                        outcome = res.get("status") or "finished"
                        summary = res.get("summary") or summary
                except OSError:
                    pass
            if done and now - (finished or started) > SERVICE_WINDOW:
                continue
            calls.append({"pr": int(n) if str(n).isdigit() else n, "ticket": (it or {}).get("id") or r.get("ticket"),
                          "title": title, "kinds": r.get("kinds") or [], "startedAt": started, "finishedAt": finished,
                          "open": not done, "outcome": outcome, "reverify": r.get("reverify"),
                          "live": keeper_live.get(r.get("ticket")) if not done else None,
                          "verdict": None if outcome != "blocked" else "retried" if retried else "stuck" if BOT_SIDE.search(summary or "") else "decision", "summary": (summary or "")[:600],
                          "url": f"https://github.com/{KEEPER_REPO}/pull/{n}"})
    calls.sort(key=lambda c: -(c["startedAt"] or 0))
    week = [c for c in calls if not c["open"]]
    return {"calls": calls[:40], "onCall": [c for c in calls if c["open"]], "tracked": tracked, "flagged": len(decisions),
            "decisions": decisions, "stuck": stuck,
            "fixed": sum(1 for c in week if c["outcome"] in ("pushed", "done", "fixed")),
            "escalated": 0}


def gh_bin():
    for c in (shutil.which("gh"), "/opt/homebrew/bin/gh", "/usr/local/bin/gh"):
        if c and os.path.exists(c):
            return c
    return None


def refresh_prs():
    keys = set()
    for p in glob.glob(os.path.join(HOME, "tmp-*", "state.json")):
        s = load(p)
        if isinstance(s, dict):
            k = pr_key(s.get("prUrl") or (s.get("pr") if isinstance(s.get("pr"), str) else None))
            # merged and closed PRs don't change again
            if k and (pr_state.get(k) or {}).get("state") not in ("MERGED", "CLOSED"):
                keys.add(k)
    for n in ((load(KEEPER_LEDGER, {}) or {}).get("prs") or {}):  # the keeper's PRs (Customer service desk)
        k = f"{KEEPER_REPO}#{n}"
        if (pr_state.get(k) or {}).get("state") not in ("MERGED", "CLOSED") or not (pr_state.get(k) or {}).get("title"):
            keys.add(k)
    gh = gh_bin()
    if not keys or not gh:
        return
    by_repo = {}
    for k in keys:
        repo, n = k.split("#")
        by_repo.setdefault(repo, []).append(int(n))
    for repo, nums in by_repo.items():
        owner, name = repo.split("/")
        for chunk in range(0, len(nums), 50):
            part = nums[chunk:chunk + 50]
            fields = " ".join(f"p{n}: pullRequest(number: {n}) {{ state mergedAt isDraft reviewDecision title }}" for n in part)
            q = f'query {{ repository(owner: "{owner}", name: "{name}") {{ {fields} }} }}'
            try:
                out = subprocess.run([gh, "api", "graphql", "-f", f"query={q}"], capture_output=True, text=True, timeout=60)
                data = json.loads(out.stdout or "{}").get("data", {}).get("repository") or {}
            except Exception as e:
                print("gh error:", e, file=sys.stderr)
                continue
            for n in part:
                r = data.get(f"p{n}")
                if r:
                    pr_state[f"{repo}#{n}"] = dict(r, checkedAt=time.time())
    with open(PR_CACHE, "w") as f:
        json.dump(pr_state, f)


def pr_refresher():
    while True:
        try:
            refresh_prs()
        except Exception as e:
            print("pr refresh error:", e, file=sys.stderr)
        time.sleep(PR_REFRESH_SECS)


def iso_ts(s):
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


ROUTINES = os.path.expanduser("~/.snowflake/bots/groups/pr-crew/routines.json")


def cron_field(spec, lo, hi):
    out = set()
    for part in spec.split(","):
        rng, _, step = part.partition("/")
        a, b = (lo, hi) if rng == "*" else (int(rng.split("-")[0]), int(rng.split("-")[-1]))
        out.update(range(a, b + 1, int(step or 1)))
    return out


def cron_next(expr, tz_name, after):
    """Next time a 5-field cron fires after `after` (epoch secs), in the routine's time zone."""
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo(tz_name) if tz_name else None
        mi, ho, dom, mo, dow = expr.split()
        M, H, D, MO = cron_field(mi, 0, 59), cron_field(ho, 0, 23), cron_field(dom, 1, 31), cron_field(mo, 1, 12)
        W = {d % 7 for d in cron_field(dow, 0, 7)}
        t = datetime.datetime.fromtimestamp(after, tz).replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
        for _ in range(60 * 24 * 8):
            if t.minute in M and t.hour in H and t.day in D and t.month in MO and (t.isoweekday() % 7) in W:
                return t.timestamp()
            t += datetime.timedelta(minutes=1)
    except Exception:
        pass
    return None


FLOOR_LOG = os.path.join(HOME, "queue", "floor-log.jsonl")
FLOOR_ROUTINES = os.path.expanduser("~/.snowflake/bots/bots/floor-manager/routines.json")


SNOWBOTS_SERVER = "SnowBots.app/Contents/Resources/server/dist/main.js"  # the app's server process: bots and routines run in it
SNOWBOTS_LOG = os.path.expanduser("~/Library/Application Support/SnowBots/logs/app-server.log")
_app = {"checked": 0, "state": None}


def snowbots_app():
    """Is the SnowBots app running? When it's down no bot, routine or Floor Manager walk runs, and the board says so.
    Local mode only (a deployed copy can't see your Mac's processes; it shows whatever the Mac last published)."""
    if MODE != "local":
        return None
    if time.time() - _app["checked"] < 10:
        return _app["state"]
    try:
        up = subprocess.run(["/usr/bin/pgrep", "-f", SNOWBOTS_SERVER], capture_output=True, timeout=5).returncode == 0
    except Exception:  # noqa: BLE001 - can't tell: say nothing rather than a false alarm
        return None
    since = None
    if not up:
        try:
            since = os.path.getmtime(SNOWBOTS_LOG)  # the app's log stops when it does
        except OSError:
            pass
    _app.update(checked=time.time(), state={"up": up, "since": since})
    return _app["state"]


def floor_state(now):
    """The Floor Manager's walks and nudges (bin/floor-check appends one line per walk, nudge, resend or wake)."""
    log = []
    try:
        with open(FLOOR_LOG) as f:
            for line in f.readlines()[-300:]:
                try:
                    log.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    walks = [e for e in log if e.get("kind") == "walk"]
    acts = [e for e in log if e.get("kind") != "walk"][-30:]
    nxt = None
    for r in (load(FLOOR_ROUTINES, {}) or {}).get("routines", []):
        if r.get("enabled"):
            nxt = (r.get("nextRunAt") or 0) / 1000 or None
            if not nxt or nxt < now - 60:
                nxt = cron_next(r.get("schedule") or "", r.get("timeZone"), now)
    return {"lastWalk": walks[-1]["at"] if walks else None, "nextWalk": nxt, "routine": bool(nxt),
            "recent": list(reversed(acts))}


FIELD_STATE = os.path.join(HOME, "scout", "field", "state.json")
FIELD_ROUTINES = os.path.expanduser("~/.snowflake/bots/bots/field-engineer/routines.json")


def field_metrics(st):
    """Headline numbers for the Field station, from the Field Engineer's newest weekly scorecard (full weeks only)."""
    sc = load(os.path.join(st.get("weeklyDir") or "", "scorecard.json"), None) if st.get("weeklyDir") else None
    if not sc:
        return []
    wk = (sc.get("weekly") or [])[:-1]  # the last row is the partial current week
    lat = sc.get("latency") or {}
    out = []

    def series(col):
        return [w.get(col) for w in wk if w.get(col) is not None]

    def add(label, kr, vals, fmt, better, target=None, note=None):
        if not vals:
            return
        out.append({"label": label, "kr": kr, "value": vals[-1], "prev": vals[-2] if len(vals) > 1 else None,
                    "series": vals[-8:], "fmt": fmt, "better": better, "target": target, "note": note})

    add("Weekly senders", "7.2.2", series("senders"), "int", "up")
    mau = sc.get("mau") or {}
    if mau:
        n, p = mau.get("now") or {}, mau.get("prev") or {}
        out.append({"label": "Accounts at 1k+ MAU", "kr": "7.2.2", "value": n.get("2k+", 0) + n.get("1k-2k", 0),
                    "prev": p.get("2k+", 0) + p.get("1k-2k", 0), "fmt": "int", "better": "up", "target": "20",
                    "note": f"{n.get('2k+', 0)} at 2k+ (target 5)"})
    nu = sc.get("newUsers") or {}
    if nu.get("returned_d2_7_rate") is not None:
        out.append({"label": "New users back on days 2-7", "kr": "7.2.3", "value": nu["returned_d2_7_rate"], "fmt": "pct",
                    "better": "up", "note": f"{int(nu.get('new_users') or 0):,} new users, first sends 8-35 days ago"})
    add("Send error rate", "7.2.2", series("send_error_rate"), "pct2", "down")
    add("Thumbs-down share", "7.2.2", series("thumbs_down_share"), "pct", "down")
    for key, label in (("cowork.app.firstLoadingIndicator", "First paint p75"), ("agent_send_time_to_first_token", "First token p75")):
        rows = lat.get(key) or []
        vals = [r.get("p75") for r in rows if r.get("p75") is not None][:-1]
        add(label, "7.4.3", vals, "ms", "down")
    return out


def field_state(now):
    """The Field Engineer's walk (bin/field-engineer pass writes scout/field/state.json): prod deploys it watched,
    open alerts, the weekly feature table and the OKR impact checks. Counts and rates only, no account names."""
    st = load(FIELD_STATE, None)
    if not st:
        return None
    nxt = None
    for r in (load(FIELD_ROUTINES, {}) or {}).get("routines", []):
        if r.get("enabled"):
            n = (r.get("nextRunAt") or 0) / 1000 or None
            if not n or n < now - 60:
                n = cron_next(r.get("schedule") or "", r.get("timeZone"), now)
            nxt = min(nxt or n, n) if n else nxt
    deps = sorted((st.get("deploys") or {}).values(), key=lambda d: d.get("day") or "", reverse=True)[:12]
    alerts = [dict(v, id=k) for k, v in (st.get("alerts") or {}).items()]
    alerts.sort(key=lambda a: a.get("opened") or "", reverse=True)
    feats = [{k: f.get(k) for k in ("id", "name", "kr", "usedUsers", "accounts", "shareOfSenders", "repeat", "useRate",
                                    "change4w", "series", "flags", "launched", "wk")} for f in st.get("features") or []]
    return {"lastPass": st.get("lastPass"), "lastWeekly": st.get("lastWeekly"), "nextWalk": nxt, "metrics": field_metrics(st),
            "deploys": deps, "waiting": sorted((st.get("waiting") or {}).values())[-3:],
            "open": [a for a in alerts if a.get("status") == "open"][:30],
            "closed": [a for a in alerts if a.get("status") != "open"][:20],
            "features": sorted(feats, key=lambda f: -(f.get("usedUsers") or 0)),
            "impact": st.get("impact") or [], "lastOutput": (st.get("lastOutput") or [])[-20:]}


def dispatch_schedule(now):
    """When the Dispatcher's routines next post `dispatch pass` (the app's own nextRunAt, else from the cron).
    There can be several (e.g. a 6:30 opener beside the half-hourly pass): report the soonest enabled one."""
    best = None
    for r in (load(ROUTINES, {}) or {}).get("routines", []):
        if r.get("runnerBotId") != "dispatcher":
            continue
        nxt = (r.get("nextRunAt") or 0) / 1000
        if nxt < now - 60:  # app closed or not rescheduled yet: work it out from the cron
            nxt = cron_next(r.get("schedule") or "", r.get("timeZone"), now)
        row = {"enabled": bool(r.get("enabled")), "schedule": r.get("schedule"), "timeZone": r.get("timeZone"),
               "next": nxt if r.get("enabled") else None,
               "last": (r.get("lastRunAt") or 0) / 1000 or None}
        if best is None or (row["next"] or float("inf")) < (best["next"] or float("inf")):
            last = max(best["last"] or 0, row["last"] or 0) if best else row["last"]
            best = row
            best["last"] = last or None
        elif row["last"] and (best["last"] or 0) < row["last"]:
            best["last"] = row["last"]
    return best


def factory_hours(now):
    """Opening hours = the hours the Dispatcher's routines run (union of their crons' hour and weekday fields, in
    their time zone). open: a pass can run this hour; closesAt: the first hour after it with no pass;
    opensAt: the soonest next pass when closed (so a 6:30 opener shows as 6:30, not the hour)."""
    rs = [r for r in (load(ROUTINES, {}) or {}).get("routines", [])
          if r.get("runnerBotId") == "dispatcher" and r.get("enabled")]
    if not rs:
        return None  # no Dispatcher routine (or it's paused): no hours to show
    try:
        from zoneinfo import ZoneInfo
        tz_name = rs[0].get("timeZone")
        tz = ZoneInfo(tz_name) if tz_name else None
        H, W, M = set(), set(), {}
        for r in rs:
            mi, ho, _, _, dow = (r.get("schedule") or "").split()
            hrs = set(cron_field(ho, 0, 23))
            H |= hrs
            W |= {d % 7 for d in cron_field(dow, 0, 7)}
            for h in hrs:
                M[h] = min(M.get(h, 59), min(cron_field(mi, 0, 59)))
    except Exception:
        return None
    in_hours = lambda t: t.hour in H and (t.isoweekday() % 7) in W
    t = datetime.datetime.fromtimestamp(now, tz)
    out = {"open": in_hours(t) and not (t.hour == min(H) and t.minute < M.get(min(H), 0)), "timeZone": tz_name, "tzAbbr": t.strftime("%Z"),
           "firstHour": min(H), "firstMinute": M.get(min(H), 0), "lastHour": max(H) + 1, "days": sorted(W)}
    if out["open"]:
        c = t.replace(minute=0, second=0, microsecond=0)
        while in_hours(c):
            c += datetime.timedelta(hours=1)
        out["closesAt"] = c.timestamp()
    else:
        out["opensAt"] = min(n for n in (cron_next(r.get("schedule"), r.get("timeZone"), now) for r in rs) if n)
    return out


CREW_STATIONS = ("brief", "code", "review", "verify", "pr")
BLOCK_RE = re.compile(r"block|stuck|sign-in|sign in|needs (the user|a fresh|you)|envDown|stopping after", re.I)


def stall_reason(path, owner):
    """The crew's latest note that says why the ticket is parked (notes are a list of strings or a string)."""
    s = load(path, {}) or {}
    notes = s.get("notes") or []
    notes = [notes] if isinstance(notes, str) else [n if isinstance(n, str) else json.dumps(n) for n in notes]
    hits = [n for n in notes if BLOCK_RE.search(n)]
    if not hits:
        return None
    role = (owner or "").replace("crew-", "")
    shas = {x[:7] for x in (s.get("remoteSha"), s.get("localSha"), (s.get("preview") or {}).get("sha")) if isinstance(x, str) and x}
    # Bots both prepend and append notes, so order says nothing: prefer one about the current head commit,
    # then one by the current owner, then the last match.
    pick = (next((n for n in reversed(hits) if any(h in n for h in shas)), None)
            or next((n for n in hits if n.lower().startswith(role)), hits[-1]))
    return " ".join(pick.split())


KEY_RE = re.compile(r"sign-in|sign in|login|blocks|blocked on|needs (the user|a fresh|you)|stopping after|broken", re.I)


def excerpt(note, limit=420):
    """The sentences of a long note that name the blocker, not its opening (which is usually context)."""
    if not note or len(note) <= limit:
        return note
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z(])", note)
    keep = [x for x in sents if KEY_RE.search(x)]
    if not keep:
        return note[:limit - 3].rstrip() + "…"
    out = ""
    for x in keep[-3:]:  # the last few: notes end with the conclusion
        if len(out) + len(x) + 1 > limit:
            break
        out = (out + " " + x).strip()
    return ("… " + out) if out else ("… " + keep[-1][: limit - 5].rstrip() + "…")


def stall_default(reason):
    if reason and re.search(r"sign-in|sign in|login", reason, re.I):
        return ("Refresh the Snowflake connection yourself, then rerun verify once. "
                "If login fails too, stop and tell me the exact error.")
    return "Where is this at? If you're blocked, tell me exactly what you need from me; otherwise pick it back up."


PACK = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))  # the crew pack (server.py may be a link into it)


def setup_info():
    """What the shared site's setup checklist needs from this Mac: the pack version, the work sources, the roles
    this person replaced (overrides/<role>.md). Never paths, queries or anything else local."""
    out = {"packVersion": None, "sources": [], "sourcesFrom": None, "overrides": []}
    try:
        with open(os.path.join(PACK, "VERSION")) as f:
            out["packVersion"] = f.read().strip()[:20] or None
    except OSError:
        pass
    try:
        sys.path.insert(0, os.path.join(PACK, "bin", "lib"))
        import factory_config as fc
        fc._cache = None  # re-read: setup may have changed it since
        mine = [x for x in fc.load().get("source") or [] if x.get("enabled", True)]
        mine = [x for x in mine if x.get("type") == "scout" or (x.get("type", "jira") == "jira" and (x.get("jql") or "").strip())]
        if mine:
            out["sources"] = [{"name": str(x.get("name") or x.get("type") or "jira")[:80], "type": x.get("type", "jira")} for x in mine]
            out["sourcesFrom"] = "factory.toml"
        else:  # crew-queue falls back to the CoWork team's queries
            team = load(os.path.join(PACK, "queue", "sources.json"), {}) or {}
            out["sources"] = [{"name": str(j.get("name") or "jira")[:80], "type": "jira"} for j in team.get("jira") or []]
            out["sourcesFrom"] = "team defaults"
    except Exception as e:  # noqa: BLE001 - a broken factory.toml shouldn't stop the floor
        out["error"] = str(e)[:120]
    out["overrides"] = sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(PACK, "overrides", "*.md")))[:20]
    return out


def snapshot():
    now = time.time()
    index = (load(os.path.join(HOME, "queue", "queue.json"), {}) or {}).get("items", {})
    dispatch = load(os.path.join(HOME, "queue", "dispatch.json"), {}) or {}
    jira = dispatch.get("jira", {})
    dispatched = dispatch.get("dispatched", {})
    items = {}

    def base(i):
        ix = index.get(i) or {}
        return {"id": i, "title": ix.get("title"), "url": ix.get("url"), "source": ix.get("source")}

    # 1. Scout cards that Triage hasn't groomed yet
    for p in glob.glob(os.path.join(HOME, "scout", "cards", "SCOUT-*.json")):
        c = load(p, {}) or {}
        i = c.get("id") or os.path.basename(p)[:-5]
        if c.get("withdrawn") or os.path.exists(os.path.join(HOME, "queue", i, "card.json")):
            continue
        it = base(i)
        it.update(station="sourced", title=c.get("title"), summary=c.get("summary"), source=c.get("source"),
                  okr=c.get("okr"), since=os.path.getmtime(p), worker="crew-scout")
        items[i] = it

    # 2. Triage's cards
    rejected = filed = 0
    for p in glob.glob(os.path.join(HOME, "queue", "*", "card.json")):
        i = os.path.basename(os.path.dirname(p))
        c = load(p, {}) or {}
        st = c.get("state")
        if st == "rejected":
            rejected += 1
            continue
        if st == "filed":
            filed += 1
            continue
        if st not in ("ready", "needs-answer"):
            continue  # picked: the tmp folder below places it
        if os.path.exists(os.path.join(HOME, f"tmp-{i}", "state.json")):
            continue
        it = base(i)
        it.update(station="ready" if st == "ready" else "groom", title=it["title"] or c.get("title"),
                  summary=c.get("summary"), size=c.get("size"), value=c.get("value"),
                  confidence=c.get("confidence"), okr=c.get("okr"), since=os.path.getmtime(p),
                  worker="dispatcher" if st == "ready" else "crew-triage",
                  questions=[q.get("ask") for q in c.get("questions") or [] if q.get("blocking")],
                  waiting=[{"ask": q.get("ask"), "default": q.get("default"), "kind": "groom", "needsUser": True}
                           for q in c.get("questions") or [] if q.get("blocking")])
        items[i] = it

    # 3. Tickets in flight
    for p in glob.glob(os.path.join(HOME, "tmp-*", "state.json")):
        folder = os.path.dirname(p)
        i = os.path.basename(folder)[4:]
        s = load(p)
        if not isinstance(s, dict):
            continue
        station = PHASE_TO_STATION.get(s.get("phase"))
        if station in OWNER_STATION.values() and OWNER_STATION.get(s.get("owner")):
            station = OWNER_STATION[s["owner"]]  # the ticket sits with whoever owns it now (Coder fixing CI after Verify, say)
        if not station:
            continue  # abandoned or unknown
        touched = newest_mtime(folder)
        url = s.get("prUrl") or (s.get("pr") if isinstance(s.get("pr"), str) else None)
        gh_pr = pr_state.get(pr_key(url) or "") or {}
        merged_at = iso_ts(gh_pr["mergedAt"]) if gh_pr.get("mergedAt") else None
        if gh_pr.get("state") == "MERGED":
            station = "shipped"  # merged is shipped, whatever phase the crew left it in
        elif gh_pr.get("state") == "CLOSED" and station in ("pr", "dock"):
            continue  # closed without merging: off the line
        elif not gh_pr and station == "dock" and (jira.get(i) or {}).get("status") == "DONE":
            station = "shipped"  # GitHub not checked yet; the Dispatcher saw it merge
        if station == "shipped" and now - (merged_at or touched) > SHIPPED_WINDOW:
            continue
        brief = load(os.path.join(folder, "brief.json"), {}) or {}
        card = load(os.path.join(HOME, "queue", i, "card.json"), {}) or {}
        it = base(i)
        waiting = [w if isinstance(w, dict) else {"ask": str(w)} for w in (s.get("waitingOnUser") or [])]
        it.update(station=station, phase=s.get("phase"), worker=s.get("owner"),
                  title=it["title"] or card.get("title") or s.get("prTitle"),
                  summary=card.get("summary") or brief.get("summary"),
                  okr=card.get("okr"), size=card.get("size"), value=card.get("value"),
                  pr=url, prNumber=pr_number(url), rework=s.get("reworkCount") or 0,
                  # The crew decides with defaults and keeps going (crew.md, Decide, don't wait), so a question with a
                  # default is an FYI; only one with no default, or marked blocking, needs the user.
                  waiting=[{"id": w.get("id"), "ask": str(w.get("ask") or w.get("question") or json.dumps(w))[:600],
                            "default": w.get("default"),
                            "needsUser": bool(w.get("blocking")) or not str(w.get("default") or "").strip()} for w in waiting],
                  thread=s.get("thread"),
                  preview=(s.get("preview") or {}).get("status"),
                  since=os.path.getmtime(p), touched=touched,
                  active=station not in ("shipped", "dock") and now - touched < ACTIVE_SECS,
                  idle=station not in ("shipped", "dock") and now - touched > IDLE_SECS,
                  mergedAt=merged_at, prState=gh_pr.get("state"), review=gh_pr.get("reviewDecision"),
                  draft=gh_pr.get("isDraft"),
                  dispatchedAt=(dispatched.get(i) or {}).get("at"),
                  jira=(jira.get(i) or {}).get("status"),
                  merged=station == "shipped")
        if not it["title"] and it["summary"]:
            first = re.split(r"(?<=[.;])\s", it["summary"], maxsplit=1)[0]
            it["title"] = first if len(first) <= 140 else first[:137].rstrip() + "…"
        if not re.fullmatch(r"(SNOW|ENG)-\d+", i):
            it["ticketless"] = True
        if it["idle"]:
            continue  # untouched for 3+ days: stale state, not work on the line (user, 2026-11-16: hide parked)
        items[i] = it

    # Re-checks: after a keeper push that changed product code, Customer Service asks the Verifier to re-verify
    # (bin/pr-keeper reverify_after_push) but leaves the crew phase at `done`, so the ticket would sit at the dock.
    # Show it at Verify until the re-check lands, as pr-keeper's reverify_pending judges it (user, 2026-11-19).
    kl = load(KEEPER_LEDGER, {}) or {}
    by_pr_rc = {it.get("prNumber"): it for it in items.values() if it.get("prNumber")}
    for n, e in (kl.get("prs") or {}).items():
        w = e.get("reverify")
        it = by_pr_rc.get(int(n)) if w and str(n).isdigit() else None
        if not it or it["station"] != "dock" or now - (w.get("askedAt") or 0) > REVERIFY_WAIT_H * 3600:
            continue
        v = load(os.path.join(HOME, "plans", f"pr{n}", "verification.json"), {}) or {}
        if (v.get("head_sha") or (v.get("env") or {}).get("head_sha") or "") == w.get("head"):
            continue  # the Verifier already re-checked this head
        it.update(station="verify", worker="crew-verifier", idle=False,
                  recheck={"head": w.get("head"), "verified": w.get("verified"), "askedAt": w.get("askedAt")})

    # Live placement: a busy bot whose recent steps name a ticket is working on it right now. Put the ticket at
    # that bot's station and mark it active, whatever state.json says (it lags hand-offs: SLS-nn sat at
    # code/crew-coder while PR Bot worked it).
    live_bots = busy["bots"] if time.time() - busy["at"] < 30 else {}
    by_pr = {it.get("prNumber"): k for k, it in items.items() if it.get("prNumber")}
    for bot in live_bots:
        for ev in reversed(activity[-300:]):
            if ev.get("bot") != bot or ev.get("kind") != "step" or now - ev.get("at", 0) > 600:
                continue
            text = ev.get("text") or ""
            keys = [k for k in re.findall(r"(?:SNOW|ENG)-\d+", text) if k in items]
            keys += [by_pr[int(n)] for n in re.findall(r"(?:#|pull/|PR )(\d{6})", text) if int(n) in by_pr]
            if not keys:
                continue
            it = items[keys[-1]]
            it.update(active=True, workingBy=bot, idle=False)
            if OWNER_STATION.get(bot) and it["station"] not in ("shipped",):
                it["station"] = OWNER_STATION[bot]
            break

    # Blocker hint: the crew often parks on an env blocker (runner sign-in, preview down) in notes only. No badge and
    # nothing for the user: the Floor Manager (bin/floor-check) nudges quiet tickets and uses this as its message.
    for i, it in items.items():
        if it["station"] not in CREW_STATIONS or it.get("active"):
            continue
        blocker = stall_reason(os.path.join(HOME, f"tmp-{i}", "state.json"), it.get("worker"))
        if blocker:
            it["blocker"] = {"note": excerpt(blocker), "suggest": stall_default(blocker)}

    # The Order desk's "Screened, waiting to groom": passed intake's rules, no card yet. The board lists them in a panel.
    to_screen = sorted(({"id": r["id"], "title": r.get("title") or "", "url": r.get("url"), "source": r.get("source"),
                         "alsoIn": r.get("alsoIn") or [], "type": r.get("type"), "priority": r.get("priority"),
                         "assignee": r.get("assignee"), "toGroom": bool(r.get("toGroom")), "firstSeen": r.get("firstSeen")}
                        for r in index.values()
                        if r.get("gate") == "pass" and not os.path.exists(os.path.join(HOME, "queue", r["id"], "card.json"))),
                       key=lambda r: (not r["toGroom"], r["firstSeen"] or ""))[:200]
    counts = {
        "candidates": len(index),
        "unscreened": sum(1 for r in index.values() if r.get("gate") == "pass" and not os.path.exists(os.path.join(HOME, "queue", r["id"], "card.json")))
        if index else 0,
        "rejected": rejected,
        "filed": filed,
    }
    bots = {}
    for bp in glob.glob(os.path.expanduser("~/.snowflake/bots/bots/*/bot.json")):
        b = load(bp, {}) or {}
        if b.get("id"):
            bots[b["id"]] = {"name": b.get("name"), "color": b.get("color"), "icon": b.get("icon"), "title": b.get("title")}
    live = {b: dict(v, step=latest_step.get(b)) for b, v in busy["bots"].items()} if time.time() - busy["at"] < 30 else {}
    return {"stations": STATIONS, "bots": bots, "setup": setup_info(), "mode": MODE, "dispatchSchedule": dispatch_schedule(now), "hours": factory_hours(now), "floor": floor_state(now), "field": field_state(now), "app": snowbots_app(), "sent": sent if MODE == "local" else {}, "busyBots": live, "activity": activity[-200:], "service": keeper_service(now, items), "items": sorted(items.values(), key=lambda x: -(x.get("touched") or x.get("since") or 0)),
            "counts": counts, "toScreen": to_screen, "at": now}


# ---------- change tracking ----------

lock = threading.Lock()
state = {"snap": None, "hash": None, "version": 0}
cond = threading.Condition(lock)


def log_moves(snap):
    prev = load(LAST, {}) or {}
    cur = {it["id"]: it["station"] for it in snap["items"]}
    moves = []
    t = snap["at"]
    for i, st in cur.items():
        if prev.get(i) != st:
            moves.append({"at": t, "id": i, "from": prev.get(i), "to": st})
    for i, st in prev.items():
        if i not in cur:
            moves.append({"at": t, "id": i, "from": st, "to": None})
    if moves and prev:  # the first run just records a baseline
        with open(EVENTS, "a") as f:
            for m in moves:
                f.write(json.dumps(m) + "\n")
    if moves or not prev:
        with open(LAST, "w") as f:
            json.dump(cur, f)


def recent_moves(n=40):
    try:
        with open(EVENTS) as f:
            lines = f.readlines()[-n:]
        return [json.loads(l) for l in reversed(lines)]
    except OSError:
        return []


def publish_snap(snap):
    """Remote mode: take a snapshot the Mac published. Returns True if it was new."""
    snap = dict(snap, mode=MODE, sent={}, receivedAt=time.time())
    key = hashlib.sha1(json.dumps({k: v for k, v in snap.items() if k not in ("at", "receivedAt")}, sort_keys=True,
                                  default=str).encode()).hexdigest()
    with cond:
        changed = key != state["hash"]
        state.update(snap=snap, hash=key, version=state["version"] + (1 if changed else 0))
        if changed:
            cond.notify_all()
    return changed


# ---------- multi-tenant floors (MULTI) ----------
tstates = {}     # tenant -> {"snap", "hash", "version"}
store = None     # tenancy.Store when FACTORY_PG_HOST is set
last_touch = {}  # tenant -> when its tenants row last got last_publish


def empty_snap():
    return {"stations": STATIONS, "bots": {}, "mode": MODE, "sent": {}, "busyBots": {}, "activity": [],
            "items": [], "moves": [], "counts": {}, "at": 0, "receivedAt": 0, "stale": True}


def snap_key(snap):
    return hashlib.sha1(json.dumps({k: v for k, v in snap.items() if k not in ("at", "receivedAt", "stale")},
                                   sort_keys=True, default=str).encode()).hexdigest()


def diff_moves(prev, snap):
    if not prev or not prev.get("items"):
        return []  # the first snapshot is a baseline
    t = snap.get("at") or time.time()
    before = {i["id"]: i.get("station") for i in prev["items"]}
    after = {i["id"]: i.get("station") for i in snap.get("items") or []}
    moves = [{"at": t, "id": i, "from": before.get(i), "to": st} for i, st in after.items() if before.get(i) != st]
    moves += [{"at": t, "id": i, "from": st, "to": None} for i, st in before.items() if i not in after]
    return moves


def publish_tenant(tenant, snap):
    """Take one user's snapshot: keep it in memory for the page and, when it changed, in Postgres."""
    snap = dict(snap, mode=MODE, sent={}, receivedAt=time.time(), stale=False)
    key = snap_key(snap)
    with lock:
        ts = tstates.get(tenant) or {}
        prev, changed = ts.get("snap"), key != ts.get("hash")
    if store:
        try:
            if changed:
                moves = diff_moves(prev, snap)
                store.touch(tenant)
                if moves:
                    store.add_moves(tenant, moves)
                if not snap.get("moves"):  # a publisher that doesn't track moves itself gets the server's
                    snap["moves"] = store.recent_moves(tenant)
                store.save_snapshot(tenant, snap)
                pv = (snap.get("setup") or {}).get("packVersion")
                if pv:
                    store.note_pack(tenant, str(pv)[:20], tenant == PUBLISHER)
                last_touch[tenant] = time.time()
            elif time.time() - last_touch.get(tenant, 0) > 60:
                store.touch(tenant)
                last_touch[tenant] = time.time()
        except Exception as e:  # keep serving from memory; the next change retries
            print("store error:", e, file=sys.stderr, flush=True)
    with cond:
        ts = tstates.setdefault(tenant, {"snap": None, "hash": None, "version": 0})
        if not changed:
            snap["moves"] = (ts["snap"] or {}).get("moves", snap.get("moves"))
        bump = changed or bool(ts["snap"] and ts["snap"].get("stale"))
        ts.update(snap=snap, hash=key, version=ts["version"] + (1 if bump else 0))
        if bump:
            cond.notify_all()
    return changed


def floor_view(headers, query):
    """(viewer, owner): whose floor this request sees. ?u=<user> picks another floor, read-only."""
    viewer = (headers.get("Sf-Context-Current-User") or "").upper()
    if not viewer and BIND in ("127.0.0.1", "localhost"):  # local testing only: who a browser without the header is
        viewer = os.environ.get("FACTORY_DEV_USER", "").upper()
    q = urllib.parse.parse_qs(query)
    u = ((q.get("u") or [""])[0]).upper()
    # Preview: the publisher sees the app as another user would (?viewas=WEIQI), to check what a new user gets.
    va = ((q.get("viewas") or [""])[0]).upper()
    if va and PUBLISHER and viewer == PUBLISHER and TENANT_RE.fullmatch(va):
        viewer = va
    if u and TENANT_RE.fullmatch(u):
        return viewer, u
    # Your own floor, even before your crew has published: it shows the default crew and the setup steps.
    return viewer, viewer if TENANT_RE.fullmatch(viewer) else FEATURED


def default_crew():
    """The floor a new user sees: the featured crew's stations and bots, idle, with no tickets."""
    with lock:
        f = (tstates.get(FEATURED) or {}).get("snap") or {}
    return dict(empty_snap(), stations=f.get("stations") or STATIONS, bots=f.get("bots") or {},
                at=0, defaultCrew=True)


def latest_pack():
    """The newest crew pack: the version the site's publisher runs (they ship the pack)."""
    with lock:
        s = (tstates.get(PUBLISHER) or {}).get("snap") or {}
    return (s.get("setup") or {}).get("packVersion")


def tenant_snap(viewer, owner):
    with lock:
        ts = tstates.get(owner)
        snap, version = (ts["snap"], ts["version"]) if ts else (None, 0)
        has = viewer in tstates
    base = snap or (default_crew() if owner == viewer else empty_snap())
    return dict(base, owner=owner, viewer=viewer, multiTenant=True, viewerHasFloor=has, hasFloor=bool(snap),
                publisher=PUBLISHER, featured=FEATURED, latestPack=latest_pack()), version


def factories():
    with lock:
        out = []
        for t, ts in tstates.items():
            s = ts["snap"] or {}
            items = s.get("items") or []
            out.append({"name": t, "at": s.get("at") or 0, "stale": bool(s.get("stale")),
                        "onLine": sum(1 for i in items if i.get("station") in ("ready", "brief", "code", "review", "verify", "pr")),
                        "atDock": sum(1 for i in items if i.get("station") == "dock"),
                        "shipped": sum(1 for i in items if i.get("station") == "shipped"),
                        "pack": (s.get("setup") or {}).get("packVersion")})
    return sorted(out, key=lambda f: -f["at"])


def load_tenants():
    global store
    host = os.environ.get("FACTORY_PG_HOST", "")
    if not host:
        print("multi-tenant without FACTORY_PG_HOST: floors live in memory only", flush=True)
        return
    import tenancy
    store = tenancy.Store(host, os.environ.get("FACTORY_PG_PASSWORD", ""))
    for attempt in range(30):  # the database may still be starting
        try:
            store.init()
            snaps = store.load_snapshots()
            break
        except Exception as e:
            print("waiting for postgres:", e, flush=True)
            time.sleep(5)
    else:
        print("postgres unavailable: floors live in memory only", flush=True)
        store = None
        return
    with lock:
        for t, s in snaps.items():
            s["stale"] = True  # until its publisher reports in again
            tstates[t] = {"snap": s, "hash": snap_key(s), "version": 1}
    print(f"loaded {len(snaps)} floor(s) from postgres", flush=True)


def remote_poller():
    """Remote mode: re-read the mounted snapshot file; flag the page stale when the Mac stops publishing."""
    seen = None
    while True:
        if MULTI:
            with cond:
                for ts in tstates.values():
                    s = ts["snap"]
                    stale = bool(s) and time.time() - s.get("receivedAt", 0) > STALE_SECS
                    if s and s.get("stale") != stale:
                        s["stale"] = stale
                        ts["version"] += 1
                        cond.notify_all()
            time.sleep(2)
            continue
        try:
            if SNAPSHOT_FILE and os.path.exists(SNAPSHOT_FILE):
                st = os.stat(SNAPSHOT_FILE)
                if (st.st_mtime, st.st_size) != seen:
                    snap = load(SNAPSHOT_FILE)
                    if isinstance(snap, dict) and "items" in snap:
                        publish_snap(snap)
                        seen = (st.st_mtime, st.st_size)
            with cond:
                s = state["snap"]
                stale = bool(s) and time.time() - s.get("receivedAt", 0) > STALE_SECS
                if s and s.get("stale") != stale:
                    s["stale"] = stale
                    state["version"] += 1
                    cond.notify_all()
        except Exception as e:
            print("remote poll error:", e, file=sys.stderr)
        time.sleep(2)


def poller():
    while True:
        try:
            snap = snapshot()
            log_moves(snap)
            snap["moves"] = recent_moves()
            key = hashlib.sha1(json.dumps({k: v for k, v in snap.items() if k != "at"}, sort_keys=True,
                                          default=str).encode()).hexdigest()
            with cond:
                if key != state["hash"]:
                    state.update(snap=snap, hash=key, version=state["version"] + 1)
                    cond.notify_all()
                else:
                    state["snap"]["at"] = snap["at"]
        except Exception as e:  # keep serving the last good snapshot
            print("poll error:", e, file=sys.stderr)
        time.sleep(2)


STATIC = {"/avatar-worker.js": ("avatar-worker.js", "text/javascript; charset=utf-8"),
          "/favicon.svg": ("favicon.svg", "image/svg+xml")}


# ---------- local mode: a ticket's files (brief.json, state.json, plans, screenshots) ----------
FILE_TYPES = {".json": "application/json; charset=utf-8", ".md": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8",
              ".log": "text/plain; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".gif": "image/gif", ".webp": "image/webp"}
FILE_MAX = 8 << 20
FILE_ORDER = ["state.json", "brief.json", "card.json", "test-plan.json", "verification.json", "pr-body.md", "pr.json", "notes.json"]


def ticket_files(i):
    """Top-level files in tmp-<id>/ and queue/<id>/ (no subfolders: code/ is a worktree). Names only come from
    a directory listing, so a request can never point outside these two folders."""
    out = []
    for folder, label in ((os.path.join(HOME, f"tmp-{i}"), f"tmp-{i}"), (os.path.join(HOME, "queue", i), f"queue/{i}")):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for n in names:
            p = os.path.join(folder, n)
            ext = os.path.splitext(n)[1].lower()
            if n.startswith(".") or ext not in FILE_TYPES or not os.path.isfile(p) or os.path.islink(p):
                continue
            st = os.stat(p)
            name = n if label.startswith("tmp-") else f"queue/{n}"
            out.append({"name": name, "folder": label, "size": st.st_size, "mtime": st.st_mtime, "path_abs": p,
                        "kind": "image" if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp") else "text"})
    plan = (load(os.path.join(HOME, f"tmp-{i}", "state.json"), {}) or {}).get("plan")
    if isinstance(plan, str) and re.fullmatch(r"plans/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.json", plan):
        p = os.path.join(HOME, plan)
        if os.path.isfile(p) and not os.path.islink(p):
            st = os.stat(p)
            out.append({"name": plan, "folder": os.path.dirname(plan), "size": st.st_size, "mtime": st.st_mtime,
                        "path_abs": p, "kind": "text"})
    rank = {n: k for k, n in enumerate(FILE_ORDER)}
    out.sort(key=lambda f: (f["kind"] == "image", rank.get(f["name"].replace("queue/", ""), 99), f["name"]))
    return out


# ---------- local mode: answer the crew in SnowBots ----------
sent = {}  # "ID#n" -> {at, text, chat}


def node_bin():
    for c in (shutil.which("node"), os.path.expanduser("~/.nix-profile/bin/node"), "/opt/homebrew/bin/node", "/usr/local/bin/node",
              os.path.expanduser("~/.snowbots/cli/current/runtime/node")):  # the SnowBots CLI ships its own node
        if c and os.path.exists(c):
            return c
    return None


def bridge(*args, timeout=60):
    node = node_bin()
    if not node:
        return {"error": "node not found"}
    out = subprocess.run([node, BRIDGE, *args], capture_output=True, text=True, timeout=timeout)
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": (out.stderr or out.stdout or "no output").strip()[-400:]}


def find_item(i):
    with lock:
        snap = state["snap"] or {}
    return next((it for it in snap.get("items", []) if it["id"] == i), None)


def target_for(it):
    """Where an answer for this ticket goes, and who it @-mentions."""
    if it["station"] == "groom":
        r = bridge("persona", "crew-triage", "Triage queue")
        m = r.get("match") or next((o for o in r.get("others") or [] if o.get("isMain")), None)
        return {"chatUri": m and m.get("chatUri"), "title": m and m.get("title"), "isMain": bool(m and m.get("isMain")),
                "lastAt": m and m.get("lastAt"), "mention": "crew-triage", "evidence": None, "error": r.get("error")}
    if it["station"] == "dock":
        # A PR at the Shipping dock is Customer Service's (keeper pass): the change goes to its own chat, where it starts a
        # keeper fix run on that PR. The crew room would hand it back to Triage instead.
        r = bridge("persona", "crew-customer-service", "Customer Service")
        m = next((o for o in [r.get("match")] + (r.get("others") or []) if o and o.get("isMain")), None) or r.get("match")
        return {"chatUri": m and m.get("chatUri"), "title": m and m.get("title"), "isMain": False, "ownChat": True,
                "lastAt": m and m.get("lastAt"), "mention": "crew-customer-service", "evidence": None, "error": r.get("error")}
    # A ticket with its own crew room (bin/crew-room, queue/rooms.json) is always answered there: searching for
    # "the newest room that mentions it" would pick Main as soon as anything in Main names the ticket.
    room = (load(os.path.join(HOME, "queue", "rooms.json"), {}) or {}).get(it["id"])
    if room and room.get("chatUri"):
        r, m = {}, {"chatUri": room["chatUri"], "title": room.get("title") or it["id"], "isMain": False,
                    "lastAt": int((room.get("at") or 0) * 1000), "evidence": None, "by": None}
    else:
        r = bridge("find", it["id"], it.get("thread") or "")
        m = r.get("match")
    station_bot = {st["id"]: st["bot"] for st in STATIONS}
    # No owner (a PR at the dock, or a stale state.json): the station's bot; the dock belongs to Customer Service.
    owner = (it.get("worker") or ("crew-customer-service" if it["station"] == "dock" else station_bot.get(it["station"])) or "crew-triage")
    owner = owner.replace("crew-reviewer", "reviewer")
    return {"chatUri": m and m.get("chatUri"), "title": m and m.get("title"), "isMain": bool(m and m.get("isMain")),
            "lastAt": m and m.get("lastAt"), "mention": owner, "evidence": m and m.get("evidence"),
            "by": m and m.get("by"), "error": r.get("error")}


def compose(it, mention, text):
    text = " ".join(text.split()) if "\n" not in text else text.strip()
    if it["station"] == "groom":
        return f"@{mention} {it['id']} blocking question: {text}"
    if it["station"] == "dock":  # Customer Service's own chat: no @-mention (bots/customer-service.md "In your own chat")
        return f"PR {it.get('prNumber') or '?'} ({it['id']}): {text}"
    tag = f" ({it['thread']})" if it.get("thread") else ""
    return f"@{mention} {it['id']}{tag}: {text}"


def messageable(it):
    """Any ticket the crew holds (or one with an open question) can take a message from the user."""
    return bool(it) and (bool(it.get("waiting")) or it.get("station") in CREW_STATIONS + ("groom", "dock"))


def deliver(key, rec):
    """Post one answer, waiting while the crew's turn holds the chat (the bridge does the waiting)."""
    fd, tmp = tempfile.mkstemp(prefix="factory-msg-", suffix=".txt")
    with os.fdopen(fd, "w") as f:
        f.write(rec["text"])
    try:
        r = bridge("send", rec["chatUri"], tmp, timeout=32 * 60)
    except Exception as e:
        r = {"ok": False, "error": str(e)}
    finally:
        os.unlink(tmp)
    rec = dict(rec, state="sent" if r.get("ok") else "failed", error=r.get("error"), doneAt=time.time(),
               waitedSeconds=r.get("waitedSeconds"))
    sent[key] = rec
    with open(SENT_LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")


# ---------- who's working right now, from SnowBots itself ----------
busy = {"bots": {}, "at": 0}
def bot_profile(b):
    """Recent activity for one bot (newest first, up to 80) and its SnowBots routines, for the profile panel."""
    evs = []
    try:
        with open(ACTIVITY) as f:
            lines = f.readlines()[-6000:]
        for ln in reversed(lines):
            try:
                e = json.loads(ln)
            except ValueError:
                continue
            if e.get("bot") == b:
                evs.append(e)
                if len(evs) >= 80:
                    break
    except OSError:
        pass
    routines = []
    try:
        with open(os.path.expanduser(f"~/.snowflake/bots/bots/{b}/routines.json")) as f:
            for r in json.load(f).get("routines", []):
                routines.append({k: r.get(k) for k in ("title", "name", "schedule", "timeZone", "enabled", "lastRunAt", "nextRunAt", "runCount")})
    except (OSError, ValueError):
        pass
    return {"id": b, "activity": evs, "routines": routines}

ACTIVITY = os.path.join(HERE, "activity.jsonl")
activity = []      # newest last: {"kind": step|said|start|finish, "at": secs, "bot", "chat", "text"}
latest_step = {}   # bot -> {"text", "at"}


def add_activity(ev):
    activity.append(ev)
    del activity[:-400]
    try:
        with open(ACTIVITY, "a") as f:
            f.write(json.dumps(ev) + "\n")
    except OSError:
        pass


# ---------- Customer service: live progress of Customer Service's keeper fix runs ----------
# A keeper "call" is a headless Claude Code run (bin/crew-code, the same engine the Coder uses) on a workspace, not a
# SnowBots chat, so busy_watcher never sees it. Poll each open run's progress over `crew-code <ticket> --status`.
keeper_live = {}   # ticket -> {"calls", "last", "at", "since"}
KEEPER_POLL_SECS = 20


def keeper_watcher():
    seen = {}
    while True:
        try:
            L = load(KEEPER_LEDGER, {}) or {}
            open_runs = [(n, r) for n, e in (L.get("prs") or {}).items() for r in e.get("runs") or [] if not r.get("done")]
            for n, r in open_runs:
                t = r.get("ticket")
                res_p = os.path.join(HOME, f"tmp-{t}", "code", "result.json")
                if os.path.exists(res_p) and os.path.getmtime(res_p) > (r.get("startedAt") or 0):
                    if keeper_live.pop(t, None) is not None:
                        add_activity({"kind": "finish", "at": time.time(), "bot": "crew-customer-service", "chat": "Customer service",
                                      "text": f"PR #{n}: fix run finished"})
                    continue
                try:
                    out = subprocess.run([os.path.join(HOME, "bin", "crew-code"), t, "--status"], capture_output=True, text=True, timeout=60)
                    d = json.loads(out.stdout[out.stdout.index("{"):])
                except Exception:
                    continue
                if d.get("exit") is not None:
                    continue
                last = (d.get("last") or "").strip()
                prev = keeper_live.get(t) or {}
                keeper_live[t] = {"calls": d.get("calls") or 0, "last": last, "at": time.time() if last != prev.get("last") else prev.get("at", time.time()),
                                  "since": r.get("startedAt")}
                if last and last != seen.get(t):
                    seen[t] = last
                    add_activity({"kind": "step", "at": time.time(), "bot": "crew-customer-service", "chat": "Customer service", "text": f"PR #{n}: {last}"})
            gone = {r.get("ticket") for _, r in open_runs}
            for t in list(keeper_live):
                if t not in gone:
                    keeper_live.pop(t, None)
        except Exception as e:
            print("keeper watch error:", e, file=sys.stderr)
        time.sleep(KEEPER_POLL_SECS)


def load_activity():
    try:
        with open(ACTIVITY) as f:
            lines = f.readlines()[-400:]
        activity.extend(json.loads(l) for l in lines if l.strip())
    except OSError:
        pass


def busy_watcher():
    """Keeps one `bridge watch` running; each line it prints is the set of crew members SnowBots shows as working."""
    while True:
        node = node_bin()
        if MODE != "local" or not node:
            return
        try:
            p = subprocess.Popen([node, BRIDGE, "watch"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for line in p.stdout:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                if d.get("kind") in ("step", "said"):
                    ev = {"kind": d["kind"], "at": d.get("at", time.time() * 1000) / 1000, "bot": d.get("bot"),
                          "chat": d.get("chat"), "text": d.get("text")}
                    add_activity(ev)
                    if d["kind"] == "step" and d.get("bot"):
                        latest_step[d["bot"]] = {"text": d["text"], "at": ev["at"]}
                elif "bots" in d:
                    before, now_bots = set(busy["bots"]), set(d["bots"])
                    if busy["at"]:
                        for b in sorted(now_bots - before):
                            add_activity({"kind": "start", "at": time.time(), "bot": b, "chat": d["bots"][b].get("chat")})
                        for b in sorted(before - now_bots):
                            add_activity({"kind": "finish", "at": time.time(), "bot": b, "chat": busy["bots"][b].get("chat")})
                    busy.update(bots=d["bots"], at=time.time())
        except Exception as e:
            print("busy watcher:", e, file=sys.stderr)
        busy.update(bots={}, at=0)
        time.sleep(10)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/healthz":
            return self.send(200, b"ok", "text/plain")
        if path in ("/", "/index.html"):
            with open(os.path.join(ASSETS, "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        if path in STATIC:
            name, ctype = STATIC[path]
            with open(os.path.join(ASSETS, name), "rb") as f:
                return self.send(200, f.read(), ctype)
        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        if path == "/api/state" and MULTI:
            return self.send(200, json.dumps(tenant_snap(*floor_view(self.headers, query))[0]).encode(), "application/json")
        if path == "/api/backup" and MULTI:  # the publisher only: every table, for factory/db/backup.py
            if not PUBLISHER or (self.headers.get("Sf-Context-Current-User") or "").upper() != PUBLISHER:
                return self.send(403, b'{"error":"only the publisher can take a backup"}', "application/json")
            if not store:
                return self.send(503, b'{"error":"no database"}', "application/json")
            data = {"takenAt": time.time(), "tables": store.export()}
            return self.send(200, json.dumps(data, default=str).encode(), "application/json")
        if path == "/api/claims" and MULTI:  # who holds these keys (?keys=SLS-nn,SLS-nn[&source=jira]), or ?mine=1
            q = urllib.parse.parse_qs(query)
            if not store:
                return self.send(503, b'{"error":"claims need the database"}', "application/json")
            source = ((q.get("source") or ["jira"])[0])[:40]
            if (q.get("mine") or [""])[0]:
                viewer = floor_view(self.headers, query)[0]
                return self.send(200, json.dumps({"owner": viewer, "claims": store.claims_of(viewer)}).encode(), "application/json")
            keys = [k for k in ((q.get("keys") or [""])[0]).split(",") if CLAIM_KEY_RE.fullmatch(k)][:200]
            return self.send(200, json.dumps({"claims": store.claims(source, keys)}).encode(), "application/json")
        if path == "/api/factories" and MULTI:
            viewer = floor_view(self.headers, query)[0]
            return self.send(200, json.dumps({"viewer": viewer, "featured": FEATURED, "factories": factories()}).encode(),
                             "application/json")
        if path == "/events" and MULTI:
            viewer, owner = floor_view(self.headers, query)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen = -1
            try:
                self.wfile.write(b"retry: 15000\n\n")  # browsers wait 15 s before reconnecting (not ~3 s), so a restart doesn't storm the ingress
                while True:
                    with cond:
                        ver = (tstates.get(owner) or {}).get("version", 0)
                        if ver == seen:
                            cond.wait(timeout=15)
                            ver = (tstates.get(owner) or {}).get("version", 0)
                    if ver == seen:
                        payload = None
                    else:
                        snap, seen = tenant_snap(viewer, owner)
                        payload = json.dumps(snap)
                    self.wfile.write((f"data: {payload}\n\n" if payload else ": keepalive\n\n").encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return
        if path == "/api/state":
            with lock:
                return self.send(200, json.dumps(state["snap"]).encode(), "application/json")
        if path == "/api/dbcheck" and REMOTE and PUBLISHER:  # phase 0 (SLS-nn): the publisher only
            if (self.headers.get("Sf-Context-Current-User") or "").upper() != PUBLISHER:
                return self.send(403, b"forbidden", "text/plain")
            import pgcheck
            return self.send(200, json.dumps(pgcheck.check(), indent=1).encode(), "application/json")
        if path == "/api/bot":  # one bot's profile panel: its recent activity (from activity.jsonl) and routines
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
            b = (q.get("id") or [""])[0]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", b):
                return self.send(400, b'{"error":"bad id"}', "application/json")
            return self.send(200, json.dumps(bot_profile(b)).encode(), "application/json")
        if path == "/api/mode":  # same-origin only: there are no CORS headers, so other sites can't read the token
            return self.send(200, json.dumps({"mode": MODE, **({"token": TOKEN} if MODE == "local" else {})}).encode(), "application/json")
        if path == "/api/target":
            if not self.local_ok():
                return
            q = dict(x.split("=", 1) for x in (self.path.split("?", 1)[1] if "?" in self.path else "").split("&") if "=" in x)
            it = find_item(urllib.parse.unquote(q.get("id", "")))
            if not messageable(it):
                return self.send(404, b'{"error":"no crew conversation for this ticket"}', "application/json")
            t = target_for(it)
            return self.send(200, json.dumps(dict(t, preview=compose(it, t["mention"], "…"))).encode(), "application/json")
        if path in ("/api/files", "/api/file"):  # a ticket's working files, read-only (local mode only)
            if not self.local_ok():
                return
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
            i = (q.get("id") or [""])[0]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", i):
                return self.send(400, b'{"error":"bad id"}', "application/json")
            if path == "/api/files":
                return self.send(200, json.dumps({"files": [{k: v for k, v in f.items() if k != "path_abs"} for f in ticket_files(i)]}).encode(), "application/json")
            name = (q.get("name") or [""])[0]
            f = next((f for f in ticket_files(i) if f["name"] == name), None)
            if not f or f["size"] > FILE_MAX:
                return self.send(404, b'{"error":"no such file, or too big to show"}', "application/json")
            with open(f["path_abs"], "rb") as fh:
                return self.send(200, fh.read(), FILE_TYPES[os.path.splitext(name)[1].lower()])
        if path == "/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            seen = -1
            try:
                self.wfile.write(b"retry: 15000\n\n")  # browsers wait 15 s before reconnecting (not ~3 s), so a restart doesn't storm the ingress
                while True:
                    with cond:
                        if state["version"] == seen:
                            cond.wait(timeout=15)
                        if state["version"] == seen:
                            payload = None
                        else:
                            seen = state["version"]
                            payload = json.dumps(state["snap"])
                    self.wfile.write((f"data: {payload}\n\n" if payload else ": keepalive\n\n").encode())
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return
        self.send(404, b"not found", "text/plain")

    def local_ok(self):
        if MODE != "local":
            self.send(404, b"not found", "text/plain")
            return False
        origin = self.headers.get("Origin") or ""
        host_ok = (self.headers.get("Host") or "").split(":")[0] in ("localhost", "127.0.0.1")
        origin_ok = not origin or re.fullmatch(r"https?://(localhost|127\.0\.0\.1)(:\d+)?", origin)
        if not (host_ok and origin_ok and self.headers.get("X-Factory-Token") == TOKEN):
            self.send(403, b'{"error":"forbidden"}', "application/json")
            return False
        return True

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/api/restore" and MULTI:  # the publisher only: replace the database with a backup
            if not PUBLISHER or (self.headers.get("Sf-Context-Current-User") or "").upper() != PUBLISHER:
                return self.send(403, b'{"error":"only the publisher can restore"}', "application/json")
            if not store:
                return self.send(503, b'{"error":"no database"}', "application/json")
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except Exception:
                return self.send(400, b'{"error":"bad json"}', "application/json")
            if body.get("confirm") != "replace everything" or not isinstance(body.get("tables"), dict):
                return self.send(400, b'{"error":"send {confirm: \\"replace everything\\", tables: ...}"}', "application/json")
            counts = store.restore(body["tables"])
            snaps = store.load_snapshots()
            with cond:
                tstates.clear()
                for t, s in snaps.items():
                    s["stale"] = True
                    tstates[t] = {"snap": s, "hash": snap_key(s), "version": 1}
                cond.notify_all()
            return self.send(200, json.dumps({"ok": True, "restored": counts}).encode(), "application/json")
        if path in ("/api/claim", "/api/release") and MULTI:  # one factory works a ticket at a time
            user = (self.headers.get("Sf-Context-Current-User") or "").upper()
            if not TENANT_RE.fullmatch(user):
                return self.send(403, b'{"error":"sign in first"}', "application/json")
            if not store:
                return self.send(503, b'{"error":"claims need the database"}', "application/json")
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except Exception:
                return self.send(400, b'{"error":"bad json"}', "application/json")
            key, source = str(body.get("key") or ""), str(body.get("source") or "jira")[:40]
            if not CLAIM_KEY_RE.fullmatch(key):
                return self.send(400, b'{"error":"bad key"}', "application/json")
            tenant = user
            as_ = str(body.get("as") or "").upper()
            if as_:  # tests: the publisher acts for a TEST_* floor
                if user != PUBLISHER or not TEST_TENANT_RE.fullmatch(as_):
                    return self.send(403, b'{"error":"you can only claim for your own floor"}', "application/json")
                tenant = as_
            if path == "/api/claim":
                hours = max(1, min(int(body.get("hours") or 24), 72))
                r = store.claim(source, key, tenant, hours)
                return self.send(200 if r["ok"] else 409, json.dumps(dict(r, key=key)).encode(), "application/json")
            force = bool(body.get("force")) and user == PUBLISHER  # the publisher can clear a stuck claim
            r = store.release(source, key, tenant, force)
            return self.send(200, json.dumps(dict(r, key=key)).encode(), "application/json")
        if path == "/api/delete-test-floor" and MULTI:  # the publisher removes a TEST_* floor and its history
            user = (self.headers.get("Sf-Context-Current-User") or "").upper()
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
            name = ((q.get("u") or [""])[0]).upper()
            if not PUBLISHER or user != PUBLISHER or not TEST_TENANT_RE.fullmatch(name):
                return self.send(403, b'{"error":"only the publisher can delete, and only TEST_ floors"}', "application/json")
            if store:
                store.delete_tenant(name)
            with cond:
                gone = tstates.pop(name, None) is not None
                cond.notify_all()
            return self.send(200, json.dumps({"ok": True, "deleted": name, "wasLoaded": gone}).encode(), "application/json")
        if path == "/api/publish" and MULTI:  # any signed-in user publishes their own floor
            user = (self.headers.get("Sf-Context-Current-User") or "").upper()
            if not TENANT_RE.fullmatch(user):
                return self.send(403, b'{"error":"sign in first"}', "application/json")
            tenant = user
            q = urllib.parse.parse_qs(self.path.split("?", 1)[1] if "?" in self.path else "")
            as_ = ((q.get("as") or [""])[0]).upper()
            if as_:  # test floors: only the publisher, only TEST_* names
                if user != PUBLISHER or not TEST_TENANT_RE.fullmatch(as_):
                    return self.send(403, b'{"error":"you can only publish your own floor"}', "application/json")
                tenant = as_
            try:
                snap = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except Exception:
                return self.send(400, b'{"error":"bad json"}', "application/json")
            if not isinstance(snap, dict) or "items" not in snap:
                return self.send(400, b'{"error":"not a snapshot"}', "application/json")
            return self.send(200, json.dumps({"ok": True, "tenant": tenant, "changed": publish_tenant(tenant, snap)}).encode(),
                             "application/json")
        if path == "/api/publish" and REMOTE and (PUBLISH_SECRET or PUBLISHER):
            user = (self.headers.get("Sf-Context-Current-User") or "").upper()
            secret_ok = PUBLISH_SECRET and secrets.compare_digest(self.headers.get("X-Factory-Publish") or "", PUBLISH_SECRET)
            if not (secret_ok or (PUBLISHER and user == PUBLISHER)):
                print("publish refused for user", user or "(none)", flush=True)
                return self.send(403, b'{"error":"forbidden"}', "application/json")
            try:
                snap = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except Exception:
                return self.send(400, b'{"error":"bad json"}', "application/json")
            if not isinstance(snap, dict) or "items" not in snap:
                return self.send(400, b'{"error":"not a snapshot"}', "application/json")
            return self.send(200, json.dumps({"ok": True, "changed": publish_snap(snap)}).encode(), "application/json")
        if path == "/api/service/answer":  # the user's reply to a Customer service "Passed to you" item (local mode only)
            if not self.local_ok():
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except Exception:
                return self.send(400, b'{"error":"bad json"}', "application/json")
            pr, ref, dismiss = body.get("pr"), str(body.get("ref") or ""), bool(body.get("dismiss"))
            text = str(body.get("text") or "").strip()
            if not isinstance(pr, int) or not re.fullmatch(r"(run:\d{1,12}|[trc]\d{1,20})", ref):
                return self.send(400, b'{"error":"bad pr or ref"}', "application/json")
            if not dismiss and not (0 < len(text) <= 4000):
                return self.send(400, b'{"error":"empty answer"}', "application/json")
            cmd = [os.path.join(HOME, "bin", "pr-keeper"), "answer", str(pr), ref]
            tmp = None
            if dismiss:
                cmd.append("--dismiss")
            else:
                fd, tmp = tempfile.mkstemp(prefix="keeper-answer-", suffix=".txt")
                with os.fdopen(fd, "w") as f:
                    f.write(text)
                cmd += ["--text-file", tmp]
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
            except subprocess.TimeoutExpired:
                return self.send(504, b'{"error":"pr-keeper took too long; check Customer Service"}', "application/json")
            finally:
                if tmp:
                    os.unlink(tmp)
            msg = (out.stdout + out.stderr).strip()
            if out.returncode:
                return self.send(409, json.dumps({"error": msg[-400:] or "pr-keeper answer failed"}).encode(), "application/json")
            return self.send(200, json.dumps({"ok": True, "out": msg.splitlines()[0][:300] if msg else ""}).encode(), "application/json")
        if path == "/api/drop":  # take a ready/grooming item out of the queue for good (local mode only)
            if not self.local_ok():
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            except Exception:
                return self.send(400, b'{"error":"bad json"}', "application/json")
            i, reason = str(body.get("id", "")), str(body.get("reason", "")).strip()[:500]
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", i):
                return self.send(400, b'{"error":"bad id"}', "application/json")
            out = subprocess.run([os.path.join(HOME, "bin", "crew-queue"), "drop", i, reason],
                                 capture_output=True, text=True, timeout=60)
            if out.returncode:
                return self.send(409, json.dumps({"error": (out.stderr or out.stdout).strip()[:300] or "drop failed"}).encode(), "application/json")
            return self.send(200, out.stdout.strip().encode() or b'{"ok":true}', "application/json")
        if path != "/api/send" or not self.local_ok():
            if path != "/api/send":
                self.send(404, b"not found", "text/plain")
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except Exception:
            return self.send(400, b'{"error":"bad json"}', "application/json")
        it = find_item(str(body.get("id", "")))
        text = str(body.get("text", "")).strip()
        if not messageable(it) or not text or len(text) > 4000:
            return self.send(400, b'{"error":"nothing to answer, or empty answer"}', "application/json")
        t = target_for(it)
        if not t.get("chatUri") or (body.get("chatUri") and body["chatUri"] != t["chatUri"]):
            return self.send(409, json.dumps({"error": "couldn't confirm the conversation; nothing sent", "target": t}).encode(), "application/json")
        n = body.get("n", 0)
        if not (n == "msg" or (isinstance(n, int) and 0 <= n < 50)):
            return self.send(400, b'{"error":"bad n"}', "application/json")
        key = f"{it['id']}#{n}"
        if (sent.get(key) or {}).get("state") == "queued":
            return self.send(409, b'{"error":"already waiting to send this one"}', "application/json")
        msg = compose(it, t["mention"], text)
        rec = {"at": time.time(), "id": it["id"], "n": body.get("n", 0), "chat": t["title"], "chatUri": t["chatUri"],
               "text": msg, "state": "queued"}
        sent[key] = rec
        threading.Thread(target=deliver, args=(key, rec), daemon=True).start()
        return self.send(202, json.dumps({"ok": True, **rec}).encode(), "application/json")


def serve():
    print(f"CoWork Software Factory ({MODE}) on http://{BIND}:{PORT}/", flush=True)
    if REMOTE:  # names only, never values
        print("publish allowed by:", "secret" if PUBLISH_SECRET else "", f"user {PUBLISHER}" if PUBLISHER else "", flush=True)
    ThreadingHTTPServer((BIND, PORT), Handler).serve_forever()


if __name__ == "__main__" and REMOTE:
    # Placeholder until the Mac's first snapshot lands, so the page renders an empty floor instead of failing.
    state.update(snap=empty_snap(), version=1)
    if MULTI:
        load_tenants()
    threading.Thread(target=remote_poller, daemon=True).start()
    serve()
elif __name__ == "__main__":
    first = snapshot()
    log_moves(first)
    first["moves"] = recent_moves()
    state.update(snap=first, version=1)
    threading.Thread(target=poller, daemon=True).start()
    threading.Thread(target=pr_refresher, daemon=True).start()
    load_activity()
    threading.Thread(target=busy_watcher, daemon=True).start()
    threading.Thread(target=keeper_watcher, daemon=True).start()
    serve()
