"""Build the standalone ChessAnalyzer.exe (Windows) with PyInstaller.

Usage (on Windows):
    pip install -r requirements.txt pyinstaller
    # put stockfish.exe in engine/stockfish/ first
    python build_windows.py
Result: dist/ChessAnalyzer.exe (no Python / Stockfish install needed
for end users).
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    stockfish_dir = ROOT / "engine" / "stockfish"
    binaries = [p for p in stockfish_dir.iterdir()
                if p.is_file() and "stockfish" in p.name.lower()
                and p.suffix.lower() == ".exe"] if stockfish_dir.exists() else []
    if not binaries:
        sys.exit("stockfish.exe not found in engine/stockfish/. Download "
                 "Stockfish from https://stockfishchess.org/download/ "
                 "and put stockfish.exe there first.")
    subprocess.check_call(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         str(ROOT / "chess_analyzer.spec")], cwd=ROOT)
    print("Built:", ROOT / "dist" / "ChessAnalyzer.exe")


if __name__ == "__main__":
    main()
