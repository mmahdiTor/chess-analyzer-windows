"""Persian/English i18n, language persistence and layout stability.

GUI tests skip automatically when PySide6 / python-chess are unavailable
(same pattern as test_worker_fake_engine).
"""

import os
import re
import string
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ui.analysis_logic import CATEGORIES  # noqa: E402
from ui.i18n import (  # noqa: E402
    CLASSIFICATION_NAMES,
    LANGUAGES,
    TRANSLATIONS,
    classification_banner,
    classification_name,
    explanation_text,
    localize_number,
    tr,
)

try:
    import chess
    import chess.pgn
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtWidgets import QApplication
    from ui.main_window import MainWindow
    HAVE_GUI = True
except Exception:  # pragma: no cover
    HAVE_GUI = False


class TranslationTableTests(unittest.TestCase):
    def test_every_key_has_fa_and_en(self):
        for key, entry in TRANSLATIONS.items():
            with self.subTest(key=key):
                self.assertEqual(set(entry), set(LANGUAGES))
                for language in LANGUAGES:
                    self.assertTrue(entry[language].strip())

    def test_placeholders_match_between_languages(self):
        formatter = string.Formatter()
        for key, entry in TRANSLATIONS.items():
            fields = {}
            for language in LANGUAGES:
                fields[language] = {
                    name for _, name, _, _ in formatter.parse(
                        entry[language]) if name}
            with self.subTest(key=key):
                self.assertEqual(fields["fa"], fields["en"])

    def test_every_key_used_in_code_exists(self):
        pattern = re.compile(
            r'(?:\btr|\.t|bind_text|bind_placeholder|bind_tooltip)'
            r'\(\s*(?:self\.\w+,\s*)?"([a-z0-9_]+)"')
        used = set()
        for path in list((ROOT / "ui").glob("*.py")) + [
                ROOT / "chesscom_downloader.py",
                ROOT / "engine" / "engine_service.py"]:
            used.update(pattern.findall(path.read_text(encoding="utf-8")))
        # Keys referenced indirectly (phase tuples, profile labels, ...).
        used.update({"phase1", "phase2", "phase3", "phase4", "phase_done"})
        missing = used - set(TRANSLATIONS)
        self.assertEqual(missing, set())

    def test_classification_names_localized(self):
        self.assertEqual(set(CLASSIFICATION_NAMES), set(CATEGORIES))
        for category in CATEGORIES:
            self.assertTrue(classification_name(category, "fa"))
            self.assertTrue(classification_name(category, "en"))
        self.assertNotEqual(classification_name("blunder", "fa"),
                            classification_name("blunder", "en"))
        self.assertEqual(classification_banner("blunder", "en"),
                         "Blunder ??")
        self.assertNotIn("?", classification_banner("blunder", "fa"))

    def test_explanations_localized(self):
        for category in CATEGORIES:
            fa = explanation_text(category, "fa", best_move="Nf3",
                                  wp_loss=5, before_wp=60, after_wp=40)
            en = explanation_text(category, "en", best_move="Nf3",
                                  wp_loss=5, before_wp=60, after_wp=40)
            self.assertTrue(fa and en)
            self.assertNotEqual(fa, en)

    def test_persian_digits(self):
        self.assertEqual(localize_number("87%", "fa"), "۸۷٪")
        self.assertEqual(localize_number("87%", "en"), "87%")
        self.assertEqual(tr("nav_home", "fa"), "خانه")
        self.assertEqual(tr("nav_home", "en"), "Home")


@unittest.skipUnless(HAVE_GUI, "PySide6/python-chess not available")
class LanguageAndLayoutGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="chess-analyzer-test-")
        QSettings.setPath(QSettings.Format.NativeFormat,
                          QSettings.Scope.UserScope, cls.tmp)
        QSettings.setPath(QSettings.Format.IniFormat,
                          QSettings.Scope.UserScope, cls.tmp)
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def make_window(self):
        window = MainWindow()
        window.resize(1440, 900)
        window.show()
        self.app.processEvents()
        self.addCleanup(window.close)
        return window

    def test_language_persists_and_switches_live(self):
        window = self.make_window()
        window.set_language("en")
        self.assertEqual(window.lang, "en")
        self.assertEqual(window.layoutDirection(),
                         Qt.LayoutDirection.LeftToRight)
        self.assertIn("Home", window.nav_buttons[0].text())
        # A fresh window reads the persisted language.
        window2 = self.make_window()
        self.assertEqual(window2.lang, "en")
        window2.set_language("fa")
        self.assertEqual(window2.layoutDirection(),
                         Qt.LayoutDirection.RightToLeft)
        self.assertIn("خانه", window2.nav_buttons[0].text())
        window3 = self.make_window()
        self.assertEqual(window3.lang, "fa")

    def test_review_layout_stable_across_moves(self):
        window = self.make_window()
        window.set_language("fa", persist=False)
        game = chess.pgn.Game()
        game.headers.update({"White": "Mahdi", "Black": "Opponent",
                             "Result": "1-0", "WhiteElo": "1500",
                             "BlackElo": "1480"})
        sans = "e4 e5 Nf3 Nc6 Bc4 Nf6 d3 Be7 Bb3 a5".split()
        node, board = game, chess.Board()
        for san in sans:
            move = board.parse_san(san)
            node = node.add_variation(move)
            board.push(move)
        window.current_game = game
        window.current_moves = list(game.mainline_moves())
        window.move_reviews = [{
            "move_index": i, "position_index": i + 1,
            "move_number": i // 2 + 1,
            "player_color": "white" if i % 2 == 0 else "black",
            "san": san,
            "category": "blunder" if san == "Bb3" else "good",
            "best_move": "c3", "best_pv": ["c3", "a5"],
            "loss": 80, "wp_loss": 18.0, "before_wp": 62.0,
            "after_wp": 54.0, "sacrifice": 0,
            "before_score": 110, "before_mate": None,
        } for i, san in enumerate(sans)]
        window.position_analysis_results = [[{
            "score": 30, "mate": None, "best_move": "a5",
            "best_move_uci": None, "pv": ["a5"],
        }] for _ in range(len(sans) + 1)]
        window.update_player_cards()
        window._show_page(window.PAGE_ANALYSIS)
        window.analysis_views.setCurrentIndex(1)
        window.go_to_position(len(sans))
        self.app.processEvents()

        widgets = [window.chess_board, window.first_button,
                   window.next_button, window.move_quality_label,
                   window.played_move_value.parentWidget(),
                   window.move_table, window.review_black_card,
                   window.review_white_card, window.win_probability_bar]
        # Navigation buttons sit under the board.
        self.assertGreater(window.first_button.mapTo(
            window, window.first_button.rect().topLeft()).y(),
            window.chess_board.mapTo(
                window, window.chess_board.rect().topLeft()).y())

        def geometries():
            result = []
            for widget in widgets:
                top_left = widget.mapTo(window, widget.rect().topLeft())
                result.append((top_left.x(), top_left.y(),
                               widget.width(), widget.height()))
            return result

        baseline = geometries()
        for position in range(len(sans) + 1):
            window.go_to_position(position)
            self.app.processEvents()
            self.assertEqual(geometries(), baseline,
                             "layout shifted at position %d" % position)
        # Label/value rows are exactly opposite in both languages.
        window.go_to_position(9)  # after 5.Bb3
        self.assertEqual(window.played_move_value.text(), "Bb3")
        window.set_language("en", persist=False)
        self.app.processEvents()
        self.assertEqual(window.move_quality_label.text(), "Blunder ??")
        self.assertEqual(window.played_move_value.text(), "Bb3")

    def test_flip_button_label_state_and_language(self):
        window = self.make_window()
        window.set_language("fa", persist=False)
        self.app.processEvents()
        # White view: label names the side to switch to; circular
        # button visible only on the top (Black) card, above board.
        self.assertFalse(window.board_flipped)
        self.assertTrue(window.flip_labels)
        self.assertEqual({label.text() for label in window.flip_labels},
                         {"تغییر دید سیاه"})
        self.assertTrue(all(
            button.width() == button.height() == 40
            for button in window.flip_circle_buttons))
        review_top = window.player_widgets["review"]["black"]
        review_bottom = window.player_widgets["review"]["white"]
        self.assertFalse(review_top["flip_control"].isHidden())
        self.assertTrue(review_bottom["flip_control"].isHidden())
        # Flip: label and top-card control swap immediately.
        window.toggle_board_orientation()
        self.app.processEvents()
        self.assertTrue(window.board_flipped)
        self.assertEqual({label.text() for label in window.flip_labels},
                         {"تغییر دید سفید"})
        self.assertFalse(review_bottom["flip_control"].isHidden())
        self.assertTrue(review_top["flip_control"].isHidden())
        # Live language switch updates the dynamic label.
        window.set_language("en", persist=False)
        self.app.processEvents()
        self.assertEqual({label.text() for label in window.flip_labels},
                         {"View as White"})
        window.toggle_board_orientation()
        self.app.processEvents()
        self.assertEqual({label.text() for label in window.flip_labels},
                         {"View as Black"})


if __name__ == "__main__":
    unittest.main()
