import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import app_paths


class AppPathsTests(unittest.TestCase):
    def test_source_run_uses_project_dir(self):
        with mock.patch.object(sys, "frozen", False, create=True), \
                mock.patch.object(sys, "_MEIPASS", None, create=True):
            self.assertEqual(app_paths.resource_dir(), app_paths.PROJECT_DIR)
            self.assertEqual(app_paths.writable_dir(), app_paths.PROJECT_DIR)

    def test_frozen_resources_use_meipass(self):
        with mock.patch.object(sys, "_MEIPASS", "/tmp/meipass", create=True):
            self.assertEqual(app_paths.resource_dir(), Path("/tmp/meipass"))

    def test_frozen_writable_dir_is_per_user(self):
        with mock.patch.object(sys, "frozen", True, create=True):
            writable = app_paths.writable_dir()
            self.assertNotEqual(writable, app_paths.PROJECT_DIR)
            self.assertEqual(writable.name, "ChessAnalyzer")

    def test_bundled_assets_exist_in_source_tree(self):
        self.assertTrue((app_paths.resource_dir() / "image" / "logo.png").exists())
        self.assertTrue((app_paths.resource_dir() / "image" / "logo.ico").exists())


if __name__ == "__main__":
    unittest.main()
