import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ui import app_config
from ui.i18n import tr


class AppConfigTests(unittest.TestCase):
    def test_developer_and_links_exact(self):
        self.assertEqual(app_config.CREATOR_NAME, "Gelon")
        self.assertEqual(
            app_config.GITHUB_URL,
            "https://github.com/mmahdiTor/chess-analyzer-windows")
        self.assertEqual(app_config.TELEGRAM_URL,
                         "https://t.me/HACK_AMNIAT_TOO")
        self.assertEqual(app_config.TWITTER_URL,
                         "https://x.com/World2676534819")

    def test_usdt_trc20_address_exact(self):
        self.assertEqual(
            app_config.DONATE_USDT_TRC20_ADDRESS,
            "TMpDBizpQ1L6hmUq4wpoTsrPAfNvZqSaqb")
        self.assertEqual(len(app_config.DONATE_USDT_TRC20_ADDRESS), 34)
        self.assertTrue(
            app_config.DONATE_USDT_TRC20_ADDRESS.startswith("T"))

    def test_about_strings_fa_en(self):
        for key in ("about_support", "about_usdt_label",
                    "about_copy_address", "about_usdt_warning",
                    "about_twitter"):
            self.assertTrue(tr(key, "fa").strip(), key)
            self.assertTrue(tr(key, "en").strip(), key)
        self.assertIn("TRC20", tr("about_usdt_label", "fa"))
        self.assertIn("TRC20", tr("about_usdt_warning", "en"))


class CopyAddressTests(unittest.TestCase):
    def test_copy_button_clipboard(self):
        try:
            from PySide6.QtWidgets import QApplication
        except Exception:
            self.skipTest("PySide6 unavailable")
        app = QApplication.instance() or QApplication([])
        from ui.main_window import MainWindow
        window = MainWindow()
        try:
            self.assertEqual(window.donate_address_label.text(),
                             app_config.DONATE_USDT_TRC20_ADDRESS)
            window._copy_donate_address()
            self.assertEqual(
                app.clipboard().text(),
                "TMpDBizpQ1L6hmUq4wpoTsrPAfNvZqSaqb")
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
