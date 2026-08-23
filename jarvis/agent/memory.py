"""Writes to memory/ and nowhere else.

One dated markdown file per remembered fact. Never called silently —
whatever gets written here, the caller must say out loud.
"""
import re
from datetime import datetime
from pathlib import Path

MEMORY_DIR = Path(__file__).resolve().parent.parent / "memory"


def _slug(text: str, max_words=6) -> str:
    words = re.sub(r"[^a-z0-9\s]", "", text.lower()).split()
    return "-".join(words[:max_words]) or "note"


def remember(fact: str) -> dict:
    fact = fact.strip()
    if not fact:
        raise ValueError("nothing to remember")

    MEMORY_DIR.mkdir(exist_ok=True)
    date_str = datetime.now().strftime("%Y-%m-%d")
    stem = f"{date_str}-{_slug(fact)}"
    path = MEMORY_DIR / f"{stem}.md"
    i = 2
    while path.exists():
        path = MEMORY_DIR / f"{stem}-{i}.md"
        i += 1

    path.write_text(f"---\ndate: {date_str}\n---\n{fact}\n", encoding="utf-8")
    return {"file": path.name, "content": fact, "date": date_str}


def list_memories() -> list:
    if not MEMORY_DIR.exists():
        return []
    return sorted(p.name for p in MEMORY_DIR.glob("*.md"))
