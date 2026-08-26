#!/usr/bin/env python3
"""One-time Google Calendar login. Run this once, after putting
GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env (see README for how to
get those from Google Cloud Console — there's no way around getting them
from Google first, this script can't create them for you).

Opens your browser, you sign in and approve, and this saves a
GOOGLE_REFRESH_TOKEN into .env so JARVIS can keep reading your calendar
without asking you to log in again.

Run: python3 connect_google_calendar.py
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "agent"))
import google_calendar  # noqa: E402

ENV_PATH = HERE.parent / ".env"


def save_refresh_token(token: str):
    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    found = False
    for i, line in enumerate(lines):
        if line.strip().startswith("GOOGLE_REFRESH_TOKEN="):
            lines[i] = f"GOOGLE_REFRESH_TOKEN={token}"
            found = True
            break
    if not found:
        lines.append(f"GOOGLE_REFRESH_TOKEN={token}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    if not google_calendar.is_configured():
        print("No GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET in .env yet.")
        print("Get those from Google Cloud Console first (see README), add them to .env,")
        print("then run this again.")
        return

    try:
        token = google_calendar.run_auth_flow()
    except google_calendar.CalendarError as e:
        print(f"Couldn't connect: {e}")
        return

    save_refresh_token(token)
    print(f"\nConnected. Saved GOOGLE_REFRESH_TOKEN to {ENV_PATH}.")
    print("Restart `python main.py` (from jarvis/agent) — it'll pull your calendar automatically from now on.")


if __name__ == "__main__":
    main()
