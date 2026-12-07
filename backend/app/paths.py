"""Where things live, both when run from the code and as the packed desktop app.

RESOURCES: files that ship with the program (read only): default folder list, built dashboard.
DATA: files the program writes: the person's folder list, previews, logs. The packed app unpacks itself to a
temporary place, so these must live in the person's own user folder to survive restarts and updates.
"""
import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # True inside the packed app (PyInstaller)


def _user_data() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "Sortify"


_BACKEND = Path(__file__).resolve().parent.parent
RESOURCES = Path(sys._MEIPASS) if FROZEN else _BACKEND
DATA = Path(os.environ["SORTER_DATA"]) if os.environ.get("SORTER_DATA") else (_user_data() if FROZEN else _BACKEND)
