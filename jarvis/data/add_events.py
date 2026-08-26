#!/usr/bin/env python3
"""Interactive: add one-off events (meetings, training, anything with a date)
to your real vault, WITHOUT touching your classes/coaches/teammates.

Contains no personal data itself — everything comes from what you type when
you run it. Safe to run as many times as you want; each event is its own
file, so re-running just adds more, never wipes anything out.

Run: python3 add_events.py
"""
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "agent"))
import data  # noqa: E402


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s or "untitled"


def ask(prompt: str) -> str:
    return input(prompt).strip()


def ask_date(prompt: str):
    while True:
        raw = ask(prompt)
        if not raw:
            return None
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()
        except ValueError:
            print("  That doesn't look like YYYY-MM-DD (example: 2026-08-28). Try again.")


def ask_category() -> str:
    while True:
        raw = ask("Is this basketball, school, or personal? (b/s/p)\n  > ").strip().lower()
        if raw in ("b", "basketball"):
            return "basketball"
        if raw in ("s", "school"):
            return "school"
        if raw in ("p", "personal"):
            return "personal"
        print("  Type b, s, or p.")


def render(title, date, time, location, category):
    lines = ["---", "type: event", f"title: {title}", "tags: event",
             f"category: {category}", f"date: {date}"]
    if time:
        lines.append(f"time: {time}")
    if location:
        lines.append(f"location: {location}")
    lines.append("---")
    body = f"{date}"
    if time:
        body += f" at {time}"
    if location:
        body += f", {location}"
    lines.append(body + ".")
    return "\n".join(lines) + "\n"


def main():
    root = data.REAL_DIR
    written = []
    print("Add events one at a time. Press Enter on a blank title when you're done.\n")
    while True:
        title = ask("Event title (blank to stop)\n  > ")
        if not title:
            break
        date = ask_date("Date, as YYYY-MM-DD, e.g. 2026-08-28 (blank to skip this one)\n  > ")
        if not date:
            print("  No date given — skipped, not saved.\n")
            continue
        time = ask("Time, e.g. 8:00 AM or 7:15-8:30 PM (blank to skip)\n  > ")
        location = ask("Location (blank to skip)\n  > ")
        category = ask_category()

        folder = root / category / "events"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{date}-{slug(title)}.md"
        path.write_text(render(title, date, time, location, category), encoding="utf-8")
        written.append(str(path.relative_to(root)))
        print(f"  Saved: {path.relative_to(root)}\n")

    if not written:
        print("Nothing written.")
        return

    print(f"Wrote {len(written)} event(s) to {root}:")
    for rel in written:
        print(f"  - {rel}")
    print("\nRestart `python main.py` (from jarvis/agent) to see these in JARVIS.")


if __name__ == "__main__":
    main()
