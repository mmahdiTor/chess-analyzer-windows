"""LEGACY PROTOTYPE - not used by the Chess Analyzer application.

This standalone script was an early experiment (fixed 0.2s per move, CSV
output).  The real analysis pipeline lives in ui/game_analyzer.py and
engine/engine_service.py.  Kept for reference only; do not build new
features on it.
"""

import chess
import chess.pgn
import chess.engine
import csv

from pathlib import Path

# مسیر موتور شطرنج
ENGINE_FOLDER = Path("engine/stockfish")

# پیدا کردن فایل اجرایی موتور
engine_files = list(ENGINE_FOLDER.rglob("*.exe"))

if not engine_files:
    raise FileNotFoundError(
        "Stockfish executable not found!"
    )

ENGINE_PATH = engine_files[0]

print("Engine:", ENGINE_PATH)

# باز کردن موتور
engine = chess.engine.SimpleEngine.popen_uci(
    str(ENGINE_PATH)
)

# تنظیم منابع مصرفی
if "Threads" in engine.options:
    engine.configure({"Threads": 2})

if "Hash" in engine.options:
    engine.configure({"Hash": 64})

# خواندن فایل PGN
with open("game.pgn", encoding="utf-8-sig") as pgn_file:
    game = chess.pgn.read_game(pgn_file)

if game is None:
    raise ValueError("No valid PGN game found!")

board = game.board()

# ذخیره نتایج
with open(
    "engine_analysis.csv",
    "w",
    newline="",
    encoding="utf-8-sig"
) as output_file:

    writer = csv.writer(output_file)

    writer.writerow([
        "Move Number",
        "Player",
        "Played Move",
        "Best Move",
        "Evaluation (Centipawn)"
    ])

    try:
        for move in game.mainline_moves():

            player = (
                "White"
                if board.turn == chess.WHITE
                else "Black"
            )

            move_number = board.fullmove_number

            # حرکت واقعی بازیکن
            played_move = board.san(move)

            # تحلیل موقعیت قبل از حرکت
            info = engine.analyse(
                board,
                chess.engine.Limit(time=0.2)
            )

            best_move = info["pv"][0]

            best_move_san = board.san(best_move)

            score = info["score"].pov(
                board.turn
            ).score(mate_score=100000)

            if score is None:
                score = 0

            print(
                f"{move_number}. {player} | "
                f"Played: {played_move} | "
                f"Best: {best_move_san} | "
                f"Eval: {score}"
            )

            writer.writerow([
                move_number,
                player,
                played_move,
                best_move_san,
                score
            ])

            # رفتن به حرکت بعدی
            board.push(move)

    finally:
        engine.quit()

print("\nAnalysis completed!")
print("Output: engine_analysis.csv")