# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: one-file, windowed ChessAnalyzer executable.

Bundles the app, image/ assets (incl. logo) and the Stockfish binary
from engine/stockfish/ so end users need no Python and no separate
Stockfish install.  Build with:  pyinstaller chess_analyzer.spec
"""

import os
import sys

ROOT = os.path.abspath(SPECPATH)

datas = [(os.path.join(ROOT, "image"), "image")]
license_file = os.path.join(ROOT, "STOCKFISH_LICENSE.txt")
if os.path.isfile(license_file):
    datas.append((license_file, "."))

# Stockfish as a real executable file inside the bundle; at runtime it
# is extracted under sys._MEIPASS/engine/stockfish/ (see app_paths.py).
binaries = []
stockfish_dir = os.path.join(ROOT, "engine", "stockfish")
for name in sorted(os.listdir(stockfish_dir)) if os.path.isdir(stockfish_dir) else []:
    path = os.path.join(stockfish_dir, name)
    if os.path.isfile(path) and "stockfish" in name.lower() and (
            name.lower().endswith(".exe") or os.access(path, os.X_OK)):
        binaries.append((path, os.path.join("engine", "stockfish")))
if not binaries:
    raise SystemExit(
        "Stockfish binary not found in engine/stockfish/. "
        "Download it from https://stockfishchess.org/download/ and put "
        "stockfish.exe there before building.")

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=["chess", "chess.engine", "chess.pgn", "psutil"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="ChessAnalyzer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX can corrupt the Stockfish binary / trigger AV flags
    console=False,  # windowed: no console window
    disable_windowed_traceback=False,
    icon=os.path.join(ROOT, "image", "logo.ico")
    if sys.platform.startswith("win") else None,
)
