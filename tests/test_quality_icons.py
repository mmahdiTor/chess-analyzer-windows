"""Every move-quality category must map to an existing PNG icon.

The board badge, move lists and report all use these PNGs (no emojis).
Parsed with AST so the test needs no GUI.
"""

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ui.analysis_logic import CATEGORIES  # noqa: E402


def _dict_literal(path, name):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return ast.literal_eval(node.value)
        if isinstance(node, ast.Attribute) and node.attr == name:
            pass
    # badge_icon_files is an attribute assignment: self.badge_icon_files = {...}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and target.attr == name:
                    return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in {path}")


class QualityIconTests(unittest.TestCase):
    def test_every_category_has_existing_png(self):
        mapping = _dict_literal(ROOT / "ui" / "main_window.py",
                                "QUALITY_ICON_FILES")
        self.assertEqual(set(mapping), set(CATEGORIES))
        for category, filename in mapping.items():
            with self.subTest(category=category):
                self.assertTrue(filename.endswith(".png"))
                self.assertTrue((ROOT / "image" / filename).is_file(),
                                f"missing icon for {category}: {filename}")

    def test_board_badge_mapping_matches(self):
        main = _dict_literal(ROOT / "ui" / "main_window.py",
                             "QUALITY_ICON_FILES")
        board = _dict_literal(ROOT / "ui" / "chess_board.py",
                              "badge_icon_files")
        self.assertEqual(board, main)

    def test_no_emoji_badge(self):
        for name in ("ui/chess_board.py", "ui/main_window.py"):
            source = (ROOT / name).read_text(encoding="utf-8")
            self.assertNotIn("GREAT_EMOJI", source, name)
            self.assertNotIn("Segoe UI Emoji", source, name)

    def test_no_piece_letter_on_animation_destination(self):
        # Regression: during move animation the destination square hid the
        # piece PNG but still received piece_symbol="N", so the letter
        # flashed in the square before the piece arrived.
        source = (ROOT / "ui" / "chess_board.py").read_text(encoding="utf-8")
        self.assertNotIn("chess.piece_symbol", source)
        self.assertIn("square != self._animated_to_square", source)

    def test_icon_strip_only_on_report_page(self):
        # Mahdi: classification icon/count strip stays on the report page,
        # not in the move-by-move review panel.
        source = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
        self.assertNotIn("review_count_labels", source)
        self.assertIn("stat_value_labels", source)


if __name__ == "__main__":
    unittest.main()
