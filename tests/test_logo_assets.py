import os
import struct
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

IMAGE_DIR = Path(__file__).resolve().parent.parent / "image"


class LogoAssetTests(unittest.TestCase):
    def test_logo_png_exists_and_is_512(self):
        path = IMAGE_DIR / "logo.png"
        self.assertTrue(path.exists())
        data = path.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((width, height), (512, 512))

    def test_logo_ico_has_all_windows_sizes(self):
        path = IMAGE_DIR / "logo.ico"
        self.assertTrue(path.exists())
        data = path.read_bytes()
        reserved, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual((reserved, kind), (0, 1))
        sizes = set()
        for index in range(count):
            entry = data[6 + index * 16: 6 + (index + 1) * 16]
            sizes.add(entry[0] or 256)  # 0 means 256 in ICO entries
        self.assertEqual(sizes, {16, 32, 48, 64, 128, 256})

    def test_logo_loads_in_app(self):
        try:
            from PySide6.QtWidgets import QApplication
        except Exception:
            self.skipTest("PySide6 unavailable")
        app = QApplication.instance() or QApplication([])
        from ui.main_window import MainWindow, app_icon, logo_pixmap
        self.assertFalse(app_icon().isNull())
        self.assertFalse(logo_pixmap(40).isNull())
        window = MainWindow()
        try:
            self.assertFalse(window.windowIcon().isNull())
            self.assertFalse(window.sidebar_logo.pixmap().isNull())
            self.assertFalse(window.about_logo.pixmap().isNull())
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
