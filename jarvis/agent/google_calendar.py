"""Google Calendar: read-only sync into the vault as type=event files.

Nobody's client secret or token lives anywhere but .env (same pattern as
voice.py's ELEVENLABS_API_KEY — gitignored, never committed). This module
never writes to Google, never sends anything, and only ever reads calendar
events (scope is calendar.readonly).

Two separate things happen here:
  1. run_auth_flow() — a ONE-TIME interactive login, run by hand from
     jarvis/data/connect_google_calendar.py. It opens your browser, you
     sign in and approve, and it hands back a refresh_token to save in
     .env. Standard library only: a throwaway local http.server catches
     Google's redirect, urllib does the token exchange.
  2. sync_to_vault() — uses that saved refresh_token (no browser, no
     interaction) to pull upcoming events and write them into the vault,
     the same "event" file shape add_events.py writes by hand.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPE = "https://www.googleapis.com/auth/calendar.readonly"

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def _load_dotenv(path: Path) -> dict:
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip()
    return out


def _env():
    """Read fresh every call — connect_google_calendar.py writes .env
    mid-run and expects the next call in the same process to see it."""
    disk = _load_dotenv(ENV_PATH)
    return {
        "GOOGLE_CLIENT_ID": os.environ.get("GOOGLE_CLIENT_ID") or disk.get("GOOGLE_CLIENT_ID", ""),
        "GOOGLE_CLIENT_SECRET": os.environ.get("GOOGLE_CLIENT_SECRET") or disk.get("GOOGLE_CLIENT_SECRET", ""),
        "GOOGLE_REFRESH_TOKEN": os.environ.get("GOOGLE_REFRESH_TOKEN") or disk.get("GOOGLE_REFRESH_TOKEN", ""),
    }


class CalendarError(Exception):
    pass


def is_configured() -> bool:
    e = _env()
    return bool(e["GOOGLE_CLIENT_ID"] and e["GOOGLE_CLIENT_SECRET"])


def is_connected() -> bool:
    return bool(_env()["GOOGLE_REFRESH_TOKEN"])


def _post_form(url, params):
    body = urllib.parse.urlencode(params).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise CalendarError(f"Google rejected that ({e.code}): {detail[:300]}")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise CalendarError(f"Can't reach Google right now ({e}).")


# ---------------------------------------------------------------- one-time login

class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        qs = urllib.parse.urlparse(self.path).query
        params = urllib.parse.parse_qs(qs)
        self.server.oauth_code = params.get("code", [None])[0]
        self.server.oauth_error = params.get("error", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        msg = "Signed in! You can close this tab and go back to the terminal." \
            if self.server.oauth_code else "Something went wrong — go back to the terminal."
        self.wfile.write(f"<html><body style='font-family:sans-serif'>{msg}</body></html>".encode())

    def log_message(self, fmt, *args):
        pass  # keep the terminal quiet during login


def run_auth_flow() -> str:
    """Opens a browser for you to sign into Google, catches the redirect on
    your own computer, exchanges it for tokens, returns the refresh_token."""
    e = _env()
    if not e["GOOGLE_CLIENT_ID"] or not e["GOOGLE_CLIENT_SECRET"]:
        raise CalendarError("No GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in .env yet.")

    server = HTTPServer(("127.0.0.1", 0), _CallbackHandler)
    server.oauth_code = None
    server.oauth_error = None
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/"

    auth_url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": e["GOOGLE_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
    })
    print(f"Opening your browser to sign into Google...\nIf it doesn't open, go to:\n{auth_url}\n")
    webbrowser.open(auth_url)

    while server.oauth_code is None and server.oauth_error is None:
        server.handle_request()
    server.server_close()

    if server.oauth_error:
        raise CalendarError(f"Google said: {server.oauth_error}")

    token_resp = _post_form(TOKEN_URL, {
        "code": server.oauth_code,
        "client_id": e["GOOGLE_CLIENT_ID"],
        "client_secret": e["GOOGLE_CLIENT_SECRET"],
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    })
    refresh_token = token_resp.get("refresh_token")
    if not refresh_token:
        raise CalendarError(
            "Google didn't send a refresh token. In your Google Account, under "
            "Security > Third-party access, remove JARVIS's access and try again.")
    return refresh_token


# ---------------------------------------------------------------- ongoing sync

def _access_token() -> str:
    e = _env()
    if not e["GOOGLE_REFRESH_TOKEN"]:
        raise CalendarError("Not connected yet — run connect_google_calendar.py first.")
    resp = _post_form(TOKEN_URL, {
        "refresh_token": e["GOOGLE_REFRESH_TOKEN"],
        "client_id": e["GOOGLE_CLIENT_ID"],
        "client_secret": e["GOOGLE_CLIENT_SECRET"],
        "grant_type": "refresh_token",
    })
    token = resp.get("access_token")
    if not token:
        raise CalendarError("Google didn't return an access token — the connection may need redoing.")
    return token


def fetch_events(days_ahead: int = 21) -> list:
    token = _access_token()
    now = datetime.utcnow()
    params = {
        "timeMin": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "timeMax": (now + timedelta(days=days_ahead)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": "50",
    }
    url = EVENTS_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise CalendarError(f"Google Calendar said no ({e.code}): {detail[:300]}")
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise CalendarError(f"Can't reach Google right now ({e}).")

    events = []
    for item in payload.get("items", []):
        start = item.get("start", {})
        date, time_str = None, None
        if "date" in start:
            date = start["date"]
        elif "dateTime" in start:
            try:
                dt = datetime.fromisoformat(start["dateTime"])
                date = dt.date().isoformat()
                hour12 = dt.hour % 12 or 12
                time_str = f"{hour12}:{dt.strftime('%M %p')}"
            except ValueError:
                continue
        if not date:
            continue
        events.append({
            "id": item.get("id", uuid.uuid4().hex),
            "title": item.get("summary", "(no title)"),
            "date": date,
            "time": time_str,
            "location": item.get("location", ""),
        })
    return events


def _slug(s: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "event"


def sync_to_vault(root: Path) -> list:
    """Fetches events, writes them as type=event files under
    personal/events/google-*.md, and clears out previously-synced ones that
    no longer exist on the calendar. Never touches files add_events.py or
    setup_real_vault.py wrote."""
    events = fetch_events()

    folder = root / "personal" / "events"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("google-*.md"):
        old.unlink()

    written = []
    for ev in events:
        lines = ["---", "type: event", f"title: {ev['title']}", "tags: event",
                 "category: calendar", f"date: {ev['date']}"]
        if ev["time"]:
            lines.append(f"time: {ev['time']}")
        if ev["location"]:
            lines.append(f"location: {ev['location']}")
        lines.append("---")
        body = ev["date"]
        if ev["time"]:
            body += f" at {ev['time']}"
        if ev["location"]:
            body += f", {ev['location']}"
        lines.append(body + ".")

        path = folder / f"google-{_slug(ev['id'])}.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(str(path.relative_to(root)))
    return written
