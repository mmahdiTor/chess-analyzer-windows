"""Unit tests for pure analysis logic (no GUI, no Stockfish)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui.analysis_logic import (  # noqa: E402
    BASE_DEPTH,
    CATEGORIES,
    DEEP_DEPTH,
    PositionCache,
    chart_score,
    classify_move,
    explanation_fa,
    is_book_move,
    is_missed_win,
    move_accuracy,
    player_win_probability,
    score_for_player,
    summarize_reviews,
    white_win_probability,
    win_probability_from_cp,
)


def result(score=0, mate=None):
    return {"score": score, "mate": mate}


class DepthPolicyTest(unittest.TestCase):
    def test_locked_depths(self):
        self.assertEqual(BASE_DEPTH, 15)
        self.assertEqual(DEEP_DEPTH, 21)


class ScoreConversionTest(unittest.TestCase):
    def test_centipawn_perspective(self):
        self.assertEqual(score_for_player(result(150), True), 150)
        self.assertEqual(score_for_player(result(150), False), -150)

    def test_mate_perspective(self):
        self.assertGreater(score_for_player(result(99997, 3), True), 9000)
        self.assertLess(score_for_player(result(99997, 3), False), -9000)
        self.assertLess(score_for_player(result(-99998, -2), True), -9000)

    def test_mate_in_zero_white_mated(self):
        # White checkmated: score sign is negative, mate == 0.
        mated = result(-100000, 0)
        self.assertEqual(chart_score(mated), -10000)
        self.assertEqual(score_for_player(mated, True), -10000)
        self.assertEqual(score_for_player(mated, False), 10000)
        self.assertEqual(white_win_probability(mated), 0.0)

    def test_mate_in_zero_black_mated(self):
        mated = result(100000, 0)
        self.assertEqual(chart_score(mated), 10000)
        self.assertEqual(score_for_player(mated, True), 10000)
        self.assertEqual(white_win_probability(mated), 100.0)

    def test_chart_clamps_centipawns(self):
        self.assertEqual(chart_score(result(5000)), 2000)
        self.assertEqual(chart_score(result(-5000)), -2000)
        self.assertEqual(chart_score(None), 0)

    def test_win_probability(self):
        self.assertAlmostEqual(win_probability_from_cp(0), 50.0, places=5)
        self.assertGreater(win_probability_from_cp(300), 70)
        self.assertLess(win_probability_from_cp(-300), 30)
        self.assertAlmostEqual(
            player_win_probability(result(300), True)
            + player_win_probability(result(300), False),
            100.0, places=5,
        )


class ClassificationTest(unittest.TestCase):
    def classify(self, **kwargs):
        defaults = dict(wp_loss=0.0, is_best=False)
        defaults.update(kwargs)
        return classify_move(**defaults)[0]

    def test_book(self):
        self.assertEqual(self.classify(is_book=True, wp_loss=30), "book")

    def test_brilliant_sacrifice(self):
        self.assertEqual(
            self.classify(wp_loss=1, is_best=True, sacrifice=320, after_wp=60),
            "brilliant",
        )
        # Exchange sacrifice (rook for minor) can also be brilliant now.
        self.assertEqual(
            self.classify(wp_loss=2, sacrifice=200, after_wp=55), "brilliant"
        )
        # A sacrifice that loses is not brilliant.
        self.assertNotEqual(
            self.classify(wp_loss=40, sacrifice=500, after_wp=10), "brilliant"
        )

    def test_great_only_good_move(self):
        self.assertEqual(
            self.classify(is_best=True, best_gap_wp=25, before_wp=55), "great"
        )

    def test_best_when_alternatives_also_fine(self):
        self.assertEqual(
            self.classify(is_best=True, best_gap_wp=3, before_wp=55), "best"
        )
        self.assertEqual(self.classify(is_best=True), "best")

    def test_great_second_line(self):
        self.assertEqual(
            self.classify(wp_loss=1, played_is_second=True, second_gap_wp=20),
            "great",
        )

    def test_excellent_good_bands(self):
        self.assertEqual(self.classify(wp_loss=1.5), "excellent")
        self.assertEqual(self.classify(wp_loss=4), "good")

    def test_inaccuracy_mistake_blunder_bands(self):
        self.assertEqual(self.classify(wp_loss=8), "inaccuracy")
        self.assertEqual(self.classify(wp_loss=15), "mistake")
        self.assertEqual(self.classify(wp_loss=35), "blunder")

    def test_context_won_position(self):
        # +800 -> +600 is still winning; wp loss is small, not a blunder.
        before = win_probability_from_cp(800)
        after = win_probability_from_cp(600)
        self.assertIn(
            self.classify(wp_loss=before - after, before_wp=before, after_wp=after),
            ("excellent", "good"),
        )

    def test_context_lost_position(self):
        # -800 -> -1000 in a lost position is not a blunder (brief example).
        before = win_probability_from_cp(-800)
        after = win_probability_from_cp(-1000)
        self.assertNotEqual(
            self.classify(wp_loss=before - after, before_wp=before, after_wp=after),
            "blunder",
        )

    def test_miss(self):
        self.assertTrue(is_missed_win(95, 50))
        self.assertTrue(is_missed_win(99, 70, before_mate_for_player=3,
                                      after_mate_for_player=None))
        self.assertFalse(is_missed_win(95, 50, is_best=True))
        self.assertFalse(is_missed_win(60, 40))
        self.assertEqual(
            self.classify(wp_loss=45, missed_win=True, before_wp=95, after_wp=50),
            "miss",
        )

    def test_mating_move_is_not_miss(self):
        # Delivering mate: before mate-in-1, after mate-in-0 for opponent.
        self.assertFalse(is_missed_win(100, 100, 1, 1, is_best=True))

    def test_explanations_exist_for_all_categories(self):
        for category in CATEGORIES:
            text = explanation_fa(category, best_move="Nf3", wp_loss=5,
                                  before_wp=80, after_wp=40, sacrifice=300)
            self.assertTrue(text.strip(), category)


class OpeningBookTest(unittest.TestCase):
    def test_ruy_lopez_is_book(self):
        moves = "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6".split()
        for index in range(len(moves)):
            self.assertTrue(is_book_move(moves, index), index)

    def test_deviation_leaves_book(self):
        moves = "e2e4 e7e5 g1f3 b8c6 a2a3".split()
        self.assertTrue(is_book_move(moves, 3))
        self.assertFalse(is_book_move(moves, 4))

    def test_sicilian_and_london(self):
        self.assertTrue(is_book_move("e2e4 c7c5 g1f3 d7d6".split(), 3))
        self.assertTrue(is_book_move("d2d4 d7d5 c1f4 g8f6".split(), 3))

    def test_out_of_range(self):
        self.assertFalse(is_book_move(["e2e4"], 5))
        self.assertFalse(is_book_move([], 0))


class StatisticsTest(unittest.TestCase):
    def test_counts_zero_filled_and_per_colour(self):
        reviews = [
            {"category": "best", "player_color": "white", "wp_loss": 0},
            {"category": "great", "player_color": "white", "wp_loss": 0},
            {"category": "blunder", "player_color": "black", "wp_loss": 60},
            {"category": "book", "player_color": "black", "wp_loss": 0},
            {"category": "missed_win", "player_color": "white", "wp_loss": 40},
        ]
        summary = summarize_reviews(reviews)
        self.assertEqual(set(summary["counts"]), set(CATEGORIES))
        self.assertEqual(summary["counts"]["best"], 1)
        self.assertEqual(summary["counts"]["miss"], 1)  # legacy alias
        self.assertEqual(summary["counts"]["brilliant"], 0)
        self.assertEqual(summary["color_counts"]["black"]["blunder"], 1)
        self.assertEqual(summary["total_moves"], 5)

    def test_accuracy_per_colour(self):
        reviews = (
            [{"category": "best", "player_color": "white", "wp_loss": 0}] * 10
            + [{"category": "blunder", "player_color": "black", "wp_loss": 50}] * 10
        )
        summary = summarize_reviews(reviews)
        self.assertGreater(summary["white_accuracy"], 95)
        self.assertLess(summary["black_accuracy"], 30)

    def test_book_excluded_from_accuracy(self):
        reviews = [{"category": "book", "player_color": "white", "wp_loss": 90}]
        self.assertEqual(summarize_reviews(reviews)["white_accuracy"], 100)

    def test_move_accuracy_bounds(self):
        self.assertAlmostEqual(move_accuracy(0), 100.0, places=1)
        self.assertEqual(move_accuracy(1000), 0.0)


class PositionCacheTest(unittest.TestCase):
    def test_hit_and_miss(self):
        cache = PositionCache()
        self.assertIsNone(cache.get("fen", 15, 1))
        cache.put("fen", 15, 1, [{"score": 10}])
        self.assertEqual(cache.get("fen", 15, 1), [{"score": 10}])
        stats = cache.stats()
        self.assertEqual((stats["hits"], stats["misses"]), (1, 1))

    def test_deeper_entry_serves_shallower(self):
        cache = PositionCache()
        cache.put("fen", 21, 3, [{"score": 1}, {"score": 2}, {"score": 3}])
        self.assertEqual(cache.get("fen", 15, 1), [{"score": 1}])
        self.assertEqual(len(cache.get("fen", 21, 3)), 3)

    def test_shallow_entry_does_not_serve_deep(self):
        cache = PositionCache()
        cache.put("fen", 15, 1, [{"score": 1}])
        self.assertIsNone(cache.get("fen", 21, 1))
        self.assertIsNone(cache.get("fen", 15, 3))

    def test_lru_eviction_and_copy_isolation(self):
        cache = PositionCache(max_entries=2)
        cache.put("a", 15, 1, [{"score": 1}])
        cache.put("b", 15, 1, [{"score": 2}])
        got = cache.get("a", 15, 1)
        got[0]["score"] = 999
        self.assertEqual(cache.get("a", 15, 1)[0]["score"], 1)
        cache.put("c", 15, 1, [{"score": 3}])
        self.assertIsNone(cache.get("b", 15, 1))


if __name__ == "__main__":
    unittest.main()


class DiskPositionCacheTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        from ui.analysis_logic import DiskPositionCache
        self.DiskPositionCache = DiskPositionCache
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.path = Path(self.tmp.name) / "cache.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def test_persists_across_instances(self):
        cache = self.DiskPositionCache(self.path, namespace="sf-test")
        cache.put(("fen", 0), 21, 3, [{"score": 1}, {"score": 2}, {"score": 3}])
        cache.close()
        reopened = self.DiskPositionCache(self.path, namespace="sf-test")
        self.assertEqual(reopened.get(("fen", 0), 15, 1), [{"score": 1}])
        self.assertEqual(len(reopened.get(("fen", 0), 21, 3)), 3)
        self.assertIsNone(reopened.get(("fen", 0), 22, 1))
        self.assertEqual(reopened.stats()["disk_hits"], 1)  # 2nd get served from promoted memory entry
        reopened.close()

    def test_namespace_isolation(self):
        cache = self.DiskPositionCache(self.path, namespace="sf-old")
        cache.put("fen", 15, 1, [{"score": 5}])
        cache.close()
        other = self.DiskPositionCache(self.path, namespace="sf-new")
        self.assertIsNone(other.get("fen", 15, 1))
        other.close()

    def test_clear_only_own_namespace(self):
        cache = self.DiskPositionCache(self.path, namespace="a")
        cache.put("fen", 15, 1, [{"score": 1}])
        cache.close()
        other = self.DiskPositionCache(self.path, namespace="b")
        other.put("fen", 15, 1, [{"score": 2}])
        other.clear()
        self.assertIsNone(other.get("fen", 15, 1))
        other.close()
        again = self.DiskPositionCache(self.path, namespace="a")
        self.assertEqual(again.get("fen", 15, 1), [{"score": 1}])
        again.close()

    def test_corrupt_file_degrades_gracefully(self):
        self.path.write_bytes(b"this is not sqlite at all" * 50)
        cache = self.DiskPositionCache(self.path, namespace="sf-test")
        cache.put("fen", 15, 1, [{"score": 7}])
        self.assertEqual(cache.get("fen", 15, 1), [{"score": 7}])
        cache.close()

    def test_size_cap_prunes_oldest(self):
        cache = self.DiskPositionCache(self.path, namespace="cap",
                                       max_entries=100)
        for i in range(130):
            cache.put(f"fen-{i}", 15, 1, [{"score": i}])
        self.assertLessEqual(cache.stats()["disk_entries"], 100)
        cache.close()


class ExpandedBookTest(unittest.TestCase):
    def test_all_book_lines_are_legal(self):
        try:
            import chess
        except Exception:
            self.skipTest("python-chess not installed")
        from ui.analysis_logic import BOOK_LINES
        self.assertGreaterEqual(len(BOOK_LINES), 90)
        for line in BOOK_LINES:
            board = chess.Board()
            for uci in line:
                move = chess.Move.from_uci(uci)
                self.assertIn(move, board.legal_moves,
                              f"{uci} in {' '.join(line)}")
                board.push(move)

    def test_expanded_lines_recognised(self):
        self.assertTrue(is_book_move(
            "e2e4 c7c5 g1f3 e7e6 d2d4 c5d4 f3d4 b8c6".split(), 7))  # Taimanov
        self.assertTrue(is_book_move(
            "d2d4 g8f6 c2c4 g7g6 b1c3 d7d5".split(), 5))  # Grunfeld
        self.assertTrue(is_book_move(
            "e2e4 e7e6 d2d4 d7d5 b1c3 f8b4".split(), 5))  # Winawer


class EngineTuningTest(unittest.TestCase):
    def test_recommended_resources(self):
        try:
            from engine.engine_service import EngineService
        except Exception:
            self.skipTest("python-chess not installed")
        cases = [
            ({"physical_cores": 1, "ram_available_gb": 4}, 1, 64),
            ({"physical_cores": 2, "ram_available_gb": 8}, 1, 128),
            ({"physical_cores": 4, "ram_available_gb": 8}, 3, 128),
            ({"physical_cores": 8, "ram_available_gb": 16}, 7, 256),
            ({"physical_cores": 16, "ram_available_gb": 32}, 8, 512),
        ]
        for info, threads, hash_mb in cases:
            got = EngineService.recommended_resources(info)
            self.assertEqual(got, {"threads": threads, "hash": hash_mb}, info)


class ExactDepthCacheTest(unittest.TestCase):
    def test_exact_depth_preferred_over_deeper(self):
        # A warm cache must reproduce the cold analysis: the depth-15
        # scan gets the depth-15 result even if depth-21 also exists.
        cache = PositionCache()
        cache.put("fen", 21, 1, [{"score": 99}])
        cache.put("fen", 15, 1, [{"score": 10}])
        self.assertEqual(cache.get("fen", 15, 1), [{"score": 10}])
        self.assertEqual(cache.get("fen", 21, 1), [{"score": 99}])
