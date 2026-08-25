#!/usr/bin/env python3
"""Interactive setup for your REAL vault — replaces data/demo/ fixtures with
your actual classes, teachers, coaches, and teammates.

Contains no personal data itself — everything below comes from what you type
when you run it, right now, on your own machine. Nothing here gets committed
to GitHub; it writes straight to your real vault folder on disk.

Run: python3 setup_real_vault.py
Safe to re-run — it only touches your real vault folder, never data/demo/.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "agent"))
import data  # noqa: E402  (agent/data.py — the only file that knows REAL_DIR)

ENV_PATH = HERE.parent / ".env"


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s or "untitled"


def ask(prompt: str) -> str:
    return input(prompt).strip()


def ask_loop(prompt: str) -> list:
    """Repeats `prompt` until you hit Enter on a blank line."""
    items = []
    print(f"{prompt} (press Enter on a blank line when you're done)")
    while True:
        line = input("  > ").strip()
        if not line:
            break
        items.append(line)
    return items


DOCS = []  # each: dict(type, title, folder, fields, body)


def add(type_, title, folder, fields=None, body=""):
    DOCS.append(dict(type=type_, title=title, folder=folder, fields=fields or {}, body=body.strip()))


def render(doc: dict) -> str:
    lines = ["---", f"type: {doc['type']}", f"title: {doc['title']}"]
    for k, v in doc["fields"].items():
        lines.append(f"{k}: {v}")
    lines.append("---")
    lines.append(doc["body"])
    return "\n".join(lines) + "\n"


def collect():
    print("Let's build your real JARVIS vault. Answer in plain English — type")
    print("what you'd actually say, not filenames or code.\n")

    print("Your classes, one per line, like: Algebra - Mrs. Meyer")
    class_lines = ask_loop("Classes (Subject - Teacher)")
    classes = []
    for line in class_lines:
        if "-" in line:
            subj, _, teacher = line.partition("-")
        else:
            subj, teacher = line, ""
        classes.append((subj.strip(), teacher.strip()))

    school = ask("\nWhat school do you go to? (blank to skip)\n  > ")

    team = ask("\nWhat's your team called? e.g. JV Girls Basketball (blank to skip)\n  > ")

    coach_names = []
    if classes:
        teacher_names = sorted({t for _, t in classes if t})
        if teacher_names:
            print("\nWhich of your teachers are ALSO your coaches? Type their names,")
            print("one per line, exactly as you typed them above.")
            coach_names = ask_loop("Coaches who are also teachers")

    extra_coaches = ask_loop("\nAny other coaches (not a teacher of yours)? One per line")

    print("\nYour teammates, one per line (just names).")
    teammates = ask_loop("Teammates")

    return classes, school, team, sorted(set(coach_names) | set(extra_coaches)), teammates


def build_docs(classes, school, team, coaches, teammates):
    DOCS.clear()
    teacher_coach_names = {c for c in coaches}

    for subject, teacher in classes:
        if not subject:
            continue
        class_fields = {"tags": "class"}
        class_body = ""
        if teacher:
            class_fields["teacher"] = f"[[{teacher}]]"
            class_body = f"Taught by [[{teacher}]]."
        add("class", subject, "school/classes", class_fields, class_body)

    # one person note per teacher, marking the ones who are also coaches
    teachers = {t for _, t in classes if t}
    for teacher in sorted(teachers):
        is_coach = teacher in teacher_coach_names
        tags = "teacher, coach, basketball" if is_coach else "teacher"
        fields = {"tags": tags, "role": "teacher, coach" if is_coach else "teacher"}
        subjects = [s for s, t in classes if t == teacher]
        body_parts = []
        if subjects:
            fields["subject"] = f"[[{subjects[0]}]]"
            body_parts.append("Teaches " + ", ".join(f"[[{s}]]" for s in subjects) + ".")
        if is_coach:
            if team:
                fields["team"] = team
                body_parts.append(f"Also coaches {team}.")
            else:
                body_parts.append("Also a coach.")
        add("person", teacher, "school/people", fields, " ".join(body_parts))

    # coaches who aren't already teachers
    for coach in sorted(teacher_coach_names - teachers):
        fields = {"tags": "coach, basketball", "role": "coach"}
        body = "Coach."
        if team:
            fields["team"] = team
            body = f"Coaches {team}."
        add("person", coach, "basketball/people", fields, body)

    for name in teammates:
        if not name:
            continue
        fields = {"tags": "teammate, basketball", "role": "teammate"}
        body = "Teammate."
        if team:
            fields["team"] = team
            body = f"Plays on {team}."
        add("person", name, "basketball/people", fields, body)

    if school:
        add("note", school, "school", {"tags": "school"}, f"{school} — where Lexi goes to school.")


def existing_file_count(root: Path) -> int:
    if not root.exists():
        return 0
    return sum(1 for _ in root.rglob("*.md"))


def write_docs(root: Path) -> list:
    written = []
    for doc in DOCS:
        folder = root / doc["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{slug(doc['title'])}.md"
        path.write_text(render(doc), encoding="utf-8")
        written.append(str(path.relative_to(root)))
    return written


def maybe_enable_real_mode():
    answer = ask("\nSwitch JARVIS from demo mode to real mode now? (edits .env) [y/N]\n  > ").lower()
    if answer != "y":
        print("Left .env alone — JARVIS is still in demo mode until you set JARVIS_DEMO=0 yourself.")
        return

    lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    found = False
    for i, line in enumerate(lines):
        if line.strip().startswith("JARVIS_DEMO="):
            lines[i] = "JARVIS_DEMO=0"
            found = True
            break
    if not found:
        lines.append("JARVIS_DEMO=0")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Set JARVIS_DEMO=0 in {ENV_PATH}.")


def main():
    classes, school, team, coaches, teammates = collect()
    build_docs(classes, school, team, coaches, teammates)

    if not DOCS:
        print("\nYou didn't enter anything, so nothing was written. Run this again when you're ready.")
        return

    root = data.REAL_DIR
    existing = existing_file_count(root)
    print(f"\nAbout to write {len(DOCS)} files to {root}")
    if existing:
        print(f"({root} already has {existing} file(s) — these will be overwritten if the titles match, everything else stays.)")
    confirm = ask("Go ahead? [y/N]\n  > ").lower()
    if confirm != "y":
        print("Stopped — nothing was written.")
        return

    written = write_docs(root)
    print(f"\nWrote {len(written)} file(s) to {root}:")
    for rel in written:
        print(f"  - {rel}")

    maybe_enable_real_mode()
    print("\nRestart `python3 main.py` (from jarvis/agent) to see this in JARVIS.")
    print("Nothing you just typed was sent anywhere or committed to GitHub — it only lives in")
    print(f"{root} on this computer.")


if __name__ == "__main__":
    main()
