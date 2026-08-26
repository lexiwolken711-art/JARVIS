"""THE ONLY FILE THAT TOUCHES MY REAL DATA.

Every other module asks this file for the vault root — nobody else reads
JARVIS_DEMO or JARVIS_REAL_DIR directly. Demo is the default: you have to
opt in to pointing JARVIS at your real folders.
"""
import os
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

DEMO_DIR = REPO_ROOT / "data" / "demo"

# Fixed "today" the demo fixtures are dated around — keeps overdue/upcoming
# logic meaningful even though the fixture dates never move. Must match the
# DEMO_TODAY used to generate them (data/generate_demo.py imports this).
DEMO_TODAY = date(2026, 1, 12)


def _load_dotenv_into_environ(path: Path) -> None:
    """.env sets JARVIS_DEMO/JARVIS_REAL_DIR too, not just the voice key —
    read it into the real process environment so os.environ.get() below
    actually sees it. setdefault() so a real shell-set env var still wins."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv_into_environ(REPO_ROOT / ".env")

# Opt in to real data with JARVIS_DEMO=0. Anything else (including unset)
# stays in demo mode.
IS_DEMO = os.environ.get("JARVIS_DEMO", "1") != "0"

# Where your real folders live, only consulted when IS_DEMO is False.
REAL_DIR = Path(os.environ.get("JARVIS_REAL_DIR", str(Path.home() / "jarvis-vault"))).expanduser()


def vault_root() -> Path:
    return DEMO_DIR if IS_DEMO else REAL_DIR


def is_demo() -> bool:
    return IS_DEMO


def today() -> date:
    return DEMO_TODAY if IS_DEMO else date.today()
