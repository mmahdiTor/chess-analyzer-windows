"""Full-game worker pipeline test with a fake engine (no Stockfish).

Skipped automatically when PySide6 / python-chess are not installed.
"""

import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import chess
    import chess.pgn
    from PySide6.QtWidgets import QApplication
    from ui.analysis_logic import PositionCache
    from ui.game_analyzer import FullGameAnalysisWorker
    HAVE_DEPS = True
except Exception:  # pragma: no cover
    HAVE_DEPS = False


class FakeEngine:
    """Material-counting fake engine with the EngineService interface."""

    threads = 1
    hash_size = 16
    VALUES = {chess.PAWN: 100, chess.KNIGHT: 320, chess.BISHOP: 330,
              chess.ROOK: 500, chess.QUEEN: 900, chess.KING: 0}

    def __init__(self):
        self.calls = []
        self.stopped = False

    def request_stop(self):
        self.stopped = True

    def close(self):
        pass

    def analyze(self, board, depth=15, multipv=1, time_limit=None):
        self.calls.append((board.fen(), depth, multipv))
        if board.is_checkmate():
            white_mated = board.turn == chess.WHITE
            return [{"score": -100000 if white_mated else 100000, "mate": 0,
                     "best_move": None, "best_move_uci": None, "pv": [],
                     "depth": depth}]
        score = 0
        for piece_type, value in self.VALUES.items():
            score += value * len(board.pieces(piece_type, chess.WHITE))
            score -= value * len(board.pieces(piece_type, chess.BLACK))
        moves = list(board.legal_moves)
        results = []
        for move in moves[:multipv]:
            results.append({
                "score": score, "mate": None,
                "best_move": board.san(move), "best_move_uci": move.uci(),
                "pv": [board.san(move)], "depth": depth,
            })
        return results or [{"score": score, "mate": None, "best_move": None,
                            "best_move_uci": None, "pv": [], "depth": depth}]


@unittest.skipUnless(HAVE_DEPS, "PySide6/python-chess not installed")
class WorkerPipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def run_worker(self, pgn, cache=None):
        game = chess.pgn.read_game(io.StringIO(pgn))
        engine = FakeEngine()
        worker = FullGameAnalysisWorker(
            game, cache=cache or PositionCache(),
            engine_factory=lambda: engine,
        )
        results, errors = [], []
        worker.result_ready.connect(results.append)
        worker.error_occurred.connect(errors.append)
        worker.run()  # synchronous: signals deliver directly
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 1)
        return results[0], engine

    def test_fools_mate_pipeline(self):
        pgn = ('[Event "Test"]\n[White "A"]\n[Black "B"]\n[Result "0-1"]\n\n'
               "1. f3 e5 2. g4 Qh4# 0-1\n")
        result, engine = self.run_worker(pgn)
        self.assertEqual(result["total_moves"], 4)
        self.assertEqual(result["depth"], 15)
        self.assertEqual(result["deep_depth"], 21)
        # Final position is checkmate: graph must not show it as equal.
        self.assertLess(result["evaluations"][-1], -9000)
        self.assertEqual(sum(result["counts"].values()), 4)
        self.assertIn("white_accuracy", result)
        # Scan used depth 15 / MultiPV 1 for every position.
        scan_calls = [c for c in engine.calls if c[1] == 15]
        self.assertTrue(all(c[2] == 1 for c in scan_calls))

    def test_book_moves_and_cache_reuse(self):
        pgn = ('[Event "Test"]\n[White "A"]\n[Black "B"]\n[Result "*"]\n\n'
               "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *\n")
        cache = PositionCache()
        result, _engine = self.run_worker(pgn, cache=cache)
        categories = [r["category"] for r in result["move_reviews"]]
        self.assertEqual(categories, ["book"] * 6)
        hits_before = cache.stats()["hits"]
        _result2, engine2 = self.run_worker(pgn, cache=cache)
        self.assertGreater(cache.stats()["hits"], hits_before)
        # Second run needs far fewer engine calls thanks to the cache.
        self.assertLess(len(engine2.calls), 7)


if __name__ == "__main__":
    unittest.main()
