@echo off
rem Build standalone ChessAnalyzer.exe (needs Python + stockfish.exe in engine\stockfish)
pip install -r requirements.txt pyinstaller
python build_windows.py
pause
