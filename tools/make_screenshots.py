"""Headless screenshots of the real app with a fabricated analysis.

Usage (from the project root):
    QT_QPA_PLATFORM=offscreen python tools/make_screenshots.py [out_dir]

Writes dashboard-fa-v3.png, report-fa-v3.png, review-fa-v3.png and
review-en-v3.png, and verifies that review-page geometry is identical
at every move position.  No Stockfish or network is used: analysis
results are fabricated, everything else is the real UI.
"""

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import chess
import chess.pgn
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

SANS = ("e4 e5 Nf3 Nc6 Bc4 Nf6 d3 Be7 O-O d6 Re1 O-O Bb3 a5 a4 Be6 "
        "Bxe6 fxe6 Nc3 Qd7 Be3 Rad8 Qd2 Kh8 Rad1 Qe8 d4 exd4 Nxd4 "
        "Nxd4 Bxd4 c5 Be3 Qg6 f3 Nh5").split()
CATEGORIES = [
    "book", "book", "best", "good", "excellent", "good", "good",
    "book", "best", "good", "excellent", "good", "blunder",
    "inaccuracy", "best", "excellent", "brilliant", "good", "great",
    "good", "best", "good", "excellent", "inaccuracy", "best",
    "mistake", "excellent", "good", "best", "good", "excellent",
    "inaccuracy", "good", "miss", "good", "excellent",
]
EVALS = [20, 25, 30, 28, 45, 40, 55, 50, 60, 58, 70, 65, 110, 30, 35,
         60, 90, 120, 110, 105, 130, 125, 140, 135, 150, 90, 95, 100,
         105, 100, 115, 110, 120, 60, 55, 70, 75]
# Position after 7.Bb3 (index 12 -> position 13) is the review shot:
# played Bb3, eval +0.30, best c3, best-branch eval +1.10.
EVALS[12] = 110
EVALS[13] = 30


def make_game(white, black, result, date, time_control, sans=SANS):
    game = chess.pgn.Game()
    game.headers.update({
        "White": white, "Black": black, "Result": result,
        "Date": date, "TimeControl": time_control,
        "Opening": "Italian Game", "ECO": "C50",
        "WhiteElo": "1500", "BlackElo": "1480",
    })
    node, board = game, chess.Board()
    for san in sans:
        move = board.parse_san(san)
        node = node.add_variation(move)
        board.push(move)
    return game


def fabricated_result(game):
    reviews, board = [], chess.Board()
    for index, san in enumerate(SANS):
        move = board.parse_san(san)
        is_white = board.turn == chess.WHITE
        category = CATEGORIES[index]
        best = "c3" if index == 12 else san
        branch = (["c3", "a5", "Bc2", "Be6", "Ng5"] if index == 12
                  else [san])
        reviews.append({
            "move_index": index, "position_index": index + 1,
            "move_number": board.fullmove_number,
            "player_color": "white" if is_white else "black",
            "san": san, "category": category,
            "best_move": best, "best_pv": branch,
            "loss": 80 if category == "blunder" else 5,
            "wp_loss": 18.0 if category == "blunder" else 1.0,
            "before_wp": 62.0, "after_wp": 54.0, "sacrifice": 0,
            "before_score": EVALS[index] if is_white else -EVALS[index],
            "before_mate": None,
        })
        board.push(move)
    counts = {}
    for category in CATEGORIES:
        counts[category] = counts.get(category, 0) + 1
    for category in ("brilliant", "great", "best", "excellent", "good",
                     "book", "inaccuracy", "mistake", "miss", "blunder"):
        counts.setdefault(category, 0)
    positions = []
    board = chess.Board()
    for index in range(len(SANS) + 1):
        best = None
        if index < len(SANS):
            best = reviews[index]["best_move"]
        positions.append([{
            "score": EVALS[index], "mate": None, "best_move": best,
            "best_move_uci": None,
            "pv": reviews[index]["best_pv"] if index < len(SANS) else [],
        }])
    return {
        "evaluations": list(EVALS), "position_analyses": positions,
        "move_reviews": reviews, "counts": counts,
        "total_moves": len(SANS), "estimated_quality": 81,
        "white_accuracy": 87, "black_accuracy": 74, "depth": 15,
    }


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    # Isolated settings so screenshots never touch the user's language.
    tmp = tempfile.mkdtemp(prefix="chess-analyzer-shots-")
    QSettings.setPath(QSettings.Format.NativeFormat,
                      QSettings.Scope.UserScope, tmp)
    QSettings.setPath(QSettings.Format.IniFormat,
                      QSettings.Scope.UserScope, tmp)
    app = QApplication(sys.argv)
    from ui.main_window import MainWindow

    window = MainWindow()
    window.set_language("fa", persist=False)
    window.resize(1440, 900)
    window.show()
    app.processEvents()

    game = make_game("Mahdi", "Opponent", "1-0", "2026.12.26", "600")
    others = [
        make_game("sara_chess", "Mahdi", "1-0", "2026.12.25", "300"),
        make_game("Mahdi", "king_hunter", "1-0", "2026.12.25", "900"),
        make_game("Mahdi", "chess_fan", "1/2-1/2", "2026.12.24", "180"),
        make_game("grandmaster", "Mahdi", "0-1", "2026.12.23", "600"),
        make_game("Mahdi", "tactician", "1-0", "2026.12.22", "600"),
        make_game("dark_piece", "Mahdi", "1-0", "2026.12.21", "180"),
    ]
    window.connected_username = "Mahdi"
    window.loaded_games = [game] + others
    window.current_game = game
    result = fabricated_result(game)
    window._summary_result = result
    window._fill_games_table(window.loaded_games)
    window._show_page(window.PAGE_HOME)
    app.processEvents()
    QTest.qWait(150)
    window.grab().save(str(out / "dashboard-fa-v3.png"))

    # Report page with the fabricated analysis (no engine run).
    window.current_moves = list(game.mainline_moves())
    window.current_position = 0
    window.position_analysis_results = [None] * (len(SANS) + 1)
    window.move_reviews = []
    window._refresh_game_info()
    window.update_player_cards()
    window.update_player_card_order()
    window.handle_full_analysis_result(result)
    window.go_to_position(5)  # Bc4 position, like the mockup
    window._show_page(window.PAGE_ANALYSIS)
    window.analysis_views.setCurrentIndex(0)
    app.processEvents()
    QTest.qWait(400)
    window.grab().save(str(out / "report-fa-v3.png"))

    # Review page at the Bb3 blunder, then verify layout stability
    # across every position before shooting both languages.
    window.analysis_views.setCurrentIndex(1)
    window.go_to_position(13)
    app.processEvents()
    QTest.qWait(400)
    widgets = {
        "board": window.chess_board, "nav_first": window.first_button,
        "nav_next": window.next_button, "banner": window.move_quality_label,
        "info_card": window.played_move_value.parentWidget(),
        "move_table": window.move_table,
        "top_card": window.review_black_card,
        "bottom_card": window.review_white_card,
        "eval_bar": window.win_probability_bar,
    }
    # Geometry in window coordinates.
    def geometry(widget):
        top_left = widget.mapTo(window, widget.rect().topLeft())
        return (top_left.x(), top_left.y(),
                widget.width(), widget.height())

    baseline = {name: geometry(w) for name, w in widgets.items()}
    for position in range(len(SANS) + 1):
        window.go_to_position(position)
        app.processEvents()
        current = {name: geometry(w) for name, w in widgets.items()}
        assert current == baseline, (
            "layout shifted at position {}: {} != {}".format(
                position, current, baseline))
    print("layout stable across {} positions".format(len(SANS) + 1))

    window.go_to_position(13)
    app.processEvents()
    QTest.qWait(400)
    window.grab().save(str(out / "review-fa-v3.png"))
    window.set_language("en", persist=False)
    app.processEvents()
    QTest.qWait(200)
    window.grab().save(str(out / "review-en-v3.png"))
    print("screenshots in", out)
    window.close()


if __name__ == "__main__":
    main()
