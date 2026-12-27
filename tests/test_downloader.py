"""Downloader validation tests with a fake HTTP layer (no network)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chesscom_downloader as dl  # noqa: E402

PGN = """[Event "Live Chess"]
[White "Mahdi"]
[Black "Opponent"]
[Result "1-0"]

1. e4 e5 2. Nf3 Nc6 1-0
"""

ARCHIVE = "https://api.chess.com/pub/player/mahdi/games/2026/12"


class FakeResponse:
    def __init__(self, status_code=200, text="", json_data=None):
        self.status_code = status_code
        self.text = text
        self._json = json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise dl.requests.HTTPError(str(self.status_code))

    def json(self):
        return self._json


class ValidationTest(unittest.TestCase):
    def test_archive_belongs_to_user(self):
        self.assertEqual(dl.validate_archive_for_user("Mahdi", ARCHIVE), ARCHIVE)
        with self.assertRaises(ValueError):
            dl.validate_archive_for_user("someoneelse", ARCHIVE)

    def test_archive_url_rules(self):
        with self.assertRaises(ValueError):
            dl.validate_archive_url("http://api.chess.com/pub/player/mahdi/games/2026/12")
        with self.assertRaises(ValueError):
            dl.validate_archive_url("https://evil.example/pub/player/mahdi/games/2026/12")

    def test_pgn_content_validation(self):
        self.assertIn("[Event", dl.validate_pgn_content(PGN, "mahdi"))
        with self.assertRaises(RuntimeError):
            dl.validate_pgn_content("<html>error</html>", "mahdi")
        with self.assertRaises(RuntimeError):
            dl.validate_pgn_content("", "mahdi")
        with self.assertRaises(RuntimeError):
            dl.validate_pgn_content(PGN, "otherplayer")


class DownloadTest(unittest.TestCase):
    def test_download_month_atomic_and_validated(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(dl, "OUTPUT_DIR", Path(tmp)), \
                    mock.patch.object(
                        dl.requests, "get",
                        return_value=FakeResponse(200, text=PGN),
                    ):
                path = dl.download_month("mahdi", ARCHIVE)
            self.assertTrue(path.exists())
            self.assertIn("Mahdi", path.read_text(encoding="utf-8"))
            self.assertFalse(path.with_suffix(".pgn.tmp").exists())

    def test_download_rejects_foreign_archive(self):
        with self.assertRaises(ValueError):
            dl.download_month(
                "mahdi",
                "https://api.chess.com/pub/player/other/games/2026/12",
            )

    def test_download_rejects_html(self):
        with mock.patch.object(
            dl.requests, "get",
            return_value=FakeResponse(200, text="<html>nope</html>"),
        ):
            with self.assertRaises(RuntimeError):
                dl.download_month("mahdi", ARCHIVE)

    def test_rate_limit_retries_then_succeeds(self):
        responses = [FakeResponse(429), FakeResponse(200, text=PGN)]
        with mock.patch.object(dl.requests, "get", side_effect=responses):
            response = dl.get_response("https://api.chess.com/x",
                                       _sleep=lambda _s: None)
        self.assertEqual(response.status_code, 200)

    def test_get_archives_filters_foreign(self):
        payload = {"archives": [
            ARCHIVE,
            "https://api.chess.com/pub/player/other/games/2026/12",
            "not-a-url",
        ]}
        with mock.patch.object(
            dl.requests, "get",
            return_value=FakeResponse(200, json_data=payload),
        ):
            self.assertEqual(dl.get_archives("mahdi"), [ARCHIVE])


if __name__ == "__main__":
    unittest.main()
