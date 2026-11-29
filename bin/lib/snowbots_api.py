"""Talk to the SnowBots App Server on this Mac over HTTP, so the crew needs only the SnowBots desktop app (not the
separate `snowbots` CLI).

The desktop app serves its API on 127.0.0.1:8787 (PORT picks another, e.g. a sandbox). It needs no token there; if
APP_SERVER_TOKEN is set it's sent as a bearer, as the CLI does.

    import snowbots_api as sb
    sb.up()                       True when the app answers
    sb.api("GET", "/bots")        the JSON reply; raises sb.Error with the server's message on a non-2xx
"""
import json
import os
import urllib.error
import urllib.request


class Error(RuntimeError):
    """The App Server refused a request, or isn't running."""


def base():
    """SNOWBOTS_URL (e.g. an SPCS endpoint), else factory.toml [snowbots] base_url, else http://127.0.0.1:$PORT (8787)."""
    if os.environ.get("SNOWBOTS_URL"):
        return os.environ["SNOWBOTS_URL"].rstrip("/")
    if not os.environ.get("PORT"):
        try:
            import factory_config as fc
            url = (fc.load().get("snowbots") or {}).get("base_url")
            if url:
                return url.rstrip("/")
        except Exception:
            pass
    return f"http://127.0.0.1:{os.environ.get('PORT') or '8787'}"


def auth_headers():
    """SNOWFLAKE_PAT (a Snowflake programmatic access token, for an SPCS-hosted SnowBots) goes in the
    Snowflake ingress format; APP_SERVER_TOKEN is the local app's own bearer token."""
    h = {"Accept": "application/json"}
    if os.environ.get("SNOWFLAKE_PAT"):
        h["Authorization"] = 'Snowflake Token="%s"' % os.environ["SNOWFLAKE_PAT"]
    elif os.environ.get("APP_SERVER_TOKEN"):
        h["Authorization"] = "Bearer " + os.environ["APP_SERVER_TOKEN"]
    return h


def api(method, path, body=None, timeout=120):
    headers = auth_headers()
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base() + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            msg = json.loads(raw).get("error") or raw
        except ValueError:
            msg = raw
        raise Error(f"{method} {path}: HTTP {e.code}: {str(msg)[:400]}") from None
    except (urllib.error.URLError, OSError) as e:
        raise Error(f"{method} {path}: SnowBots isn't answering at {base()} ({e}). Is SnowBots running there? (set SNOWBOTS_URL or factory.toml [snowbots] base_url).") from None
    return json.loads(raw or b"{}")


def up():
    try:
        urllib.request.urlopen(urllib.request.Request(base() + "/healthz", headers=auth_headers()), timeout=5).read()
        return True
    except Exception:
        return False
