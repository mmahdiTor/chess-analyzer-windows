"""Resource and writable-data paths, correct both from source and frozen.

When packaged with PyInstaller (onefile), bundled read-only resources
(image/, engine/stockfish/) are extracted to ``sys._MEIPASS`` while
writable data (downloaded games, log) must live in a per-user folder,
because the extraction folder is temporary.  From source everything
stays in the project folder, exactly as before.
"""

import os
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def resource_dir():
    """Folder containing bundled read-only resources (image/, engine/)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return PROJECT_DIR


def writable_dir():
    """Folder for writable user data (downloaded games, log file)."""
    if not is_frozen():
        return PROJECT_DIR
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(
            Path.home() / "AppData" / "Local")
        return Path(base) / "ChessAnalyzer"
    return Path.home() / ".local" / "share" / "ChessAnalyzer"
