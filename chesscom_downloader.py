
import io
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import chess.pgn
import requests

from app_paths import writable_dir
from ui.i18n import tr

logger = logging.getLogger(__name__)


# --------------------------------------------------
# Configuration
# --------------------------------------------------

BASE_URL = "https://api.chess.com/pub"

# محل ذخیره بازی‌ها:
# ChessAnalyzer/data/games/
PROJECT_DIR = writable_dir()
OUTPUT_DIR = PROJECT_DIR / "data" / "games"

# NOTE: the output directory is created lazily on download, not at import
# time, so importing this module never fails on a read-only install.

HEADERS = {
    "User-Agent": "ChessAnalyzer/1.0 (desktop chess analysis tool)",
    "Accept": "application/json, text/plain, */*",
}

TIMEOUT = 30


# --------------------------------------------------
# Validation
# --------------------------------------------------

def validate_username(username, lang="fa"):
    username = str(username).strip().lower()

    if not re.fullmatch(r"[a-z0-9_-]+", username):
        raise ValueError(tr("err_username_format", lang))

    return username


def validate_archive_url(archive_url, lang="fa"):
    if not isinstance(archive_url, str):
        raise ValueError(tr("err_archive_url", lang))

    parsed = urlparse(archive_url)

    if parsed.scheme != "https" or parsed.netloc.lower() != "api.chess.com":
        raise ValueError(tr("err_archive_url", lang))

    if not re.search(r"/games/\d{4}/\d{2}/?$", parsed.path):
        raise ValueError(tr("err_archive_format", lang))

    return archive_url.rstrip("/")


def validate_archive_for_user(username, archive_url, lang="fa"):
    """Ensure the archive URL really belongs to ``username``."""
    username = validate_username(username, lang)
    archive_url = validate_archive_url(archive_url, lang)
    match = re.search(
        r"/player/([^/]+)/games/\d{4}/\d{2}$", urlparse(archive_url).path
    )
    if not match or match.group(1).lower() != username:
        raise ValueError(tr("err_archive_owner", lang))
    return archive_url


def validate_pgn_content(pgn_text, username=None, lang="fa"):
    """Validate downloaded text is real PGN (not an HTML error page)."""
    text = (pgn_text or "").strip()
    if not text or text.startswith("<") or "[Event" not in text:
        raise RuntimeError(tr("err_pgn_content", lang))
    game = chess.pgn.read_game(io.StringIO(text))
    if game is None or game.errors:
        raise RuntimeError(tr("err_pgn_content", lang))
    if username:
        players = {
            str(game.headers.get("White", "")).strip().lower(),
            str(game.headers.get("Black", "")).strip().lower(),
        }
        if validate_username(username, lang) not in players:
            raise RuntimeError(
                tr("err_games_owner", lang)
            )
    return text


# --------------------------------------------------
# HTTP Request
# --------------------------------------------------

def get_response(url, _retries=2, _sleep=time.sleep, lang="fa"):
    attempt = 0
    while True:
        try:
            response = requests.get(
                url,
                headers=HEADERS,
                timeout=TIMEOUT,
            )

            if response.status_code == 429:
                if attempt < _retries:
                    attempt += 1
                    logger.warning(
                        "Chess.com rate limit (429) for %s; retry %s", url, attempt
                    )
                    _sleep(min(30, 5 * attempt))
                    continue
                raise RuntimeError(tr("err_rate_limit", lang))

            if response.status_code == 404:
                raise RuntimeError(
                    tr("err_not_found_chesscom", lang)
                )

            response.raise_for_status()
            return response

        except RuntimeError:
            raise
        except requests.Timeout as error:
            logger.exception("Chess.com request timed out: %s", url)
            raise RuntimeError(tr("err_timeout", lang)) from error
        except requests.ConnectionError as error:
            logger.exception("Chess.com connection failed: %s", url)
            raise RuntimeError(tr("err_connection", lang)) from error
        except requests.HTTPError as error:
            logger.exception("Chess.com HTTP error: %s", url)
            raise RuntimeError(
                tr("err_server", lang, error=error)
            ) from error
        except requests.RequestException as error:
            logger.exception("Chess.com request failed: %s", url)
            raise RuntimeError(
                tr("err_network", lang, error=error)
            ) from error


# --------------------------------------------------
# Get Monthly Archives
# --------------------------------------------------

def get_archives(username, lang="fa"):
    username = validate_username(username, lang)

    url = f"{BASE_URL}/player/{username}/games/archives"

    response = get_response(url, lang=lang)

    try:
        data = response.json()
    except ValueError as error:
        raise RuntimeError(
            tr("err_response_invalid", lang)
        ) from error

    archives = data.get("archives")

    if archives is None:
        raise RuntimeError(
            tr("err_archives_missing", lang)
        )

    if not isinstance(archives, list):
        raise RuntimeError(
            tr("err_archives_structure", lang)
        )

    # فقط آدرس‌های معتبر آرشیو ماهانه پذیرفته می‌شوند.
    valid_archives = []

    for archive in archives:
        try:
            valid_archives.append(
                validate_archive_for_user(username, archive, lang)
            )
        except ValueError:
            logger.warning("Skipping invalid/foreign archive URL: %r", archive)
            continue

    return valid_archives


# --------------------------------------------------
# Download Selected Month
# --------------------------------------------------

def download_month(username, archive_url, lang="fa"):
    username = validate_username(username, lang)
    archive_url = validate_archive_for_user(username, archive_url, lang)

    # دریافت فایل PGN
    pgn_url = archive_url + "/pgn"

    response = get_response(pgn_url, lang=lang)

    pgn_text = response.text.strip()

    if not pgn_text:
        raise RuntimeError(
            tr("err_no_games_month", lang)
        )

    pgn_text = validate_pgn_content(pgn_text, username, lang)

    # استخراج سال و ماه
    match = re.search(
        r"/games/(\d{4})/(\d{2})$",
        archive_url,
    )

    if not match:
        raise RuntimeError(
            tr("err_archive_date", lang)
        )

    year, month = match.groups()

    # ساخت مسیر ذخیره
    filename = OUTPUT_DIR / (
        f"{username}_{year}_{month}.pgn"
    )

    try:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        # Atomic save: write to a temp file in the same folder, then
        # replace, so an interrupted download never corrupts the old file.
        temp_path = filename.with_suffix(filename.suffix + ".tmp")
        temp_path.write_text(pgn_text + "\n", encoding="utf-8")
        os.replace(temp_path, filename)

    except OSError as error:
        logger.exception("Saving PGN failed: %s", filename)
        raise RuntimeError(
            tr("err_save_pgn", lang, error=error)
        ) from error

    return filename


# --------------------------------------------------
# Download All Months (Optional)
# --------------------------------------------------

def download_all_months(username, lang="fa"):
    username = validate_username(username, lang)

    archives = get_archives(username, lang)

    downloaded_files = []

    for archive in archives:
        file_path = download_month(
            username,
            archive,
            lang,
        )

        downloaded_files.append(file_path)

    return downloaded_files


# --------------------------------------------------
# Standalone Terminal Test
# --------------------------------------------------

def main():
    username = input(
        "Chess.com username: "
    ).strip().lower()

    try:
        username = validate_username(username)

        print("\nGetting archives...")

        archives = get_archives(username)

        if not archives:
            print("No public game archives found.")
            return

        print(f"\nFound {len(archives)} archives:\n")

        for index, archive in enumerate(
            archives,
            start=1,
        ):
            match = re.search(
                r"/(\d{4})/(\d{2})$",
                archive,
            )

            if match:
                year, month = match.groups()
                print(f"{index}. {month}/{year}")
            else:
                print(f"{index}. {archive}")

        choice = input(
            "\nEnter archive number or A for all: "
        ).strip().lower()

        if choice == "a":
            for archive in archives:
                path = download_month(
                    username,
                    archive,
                )
                print("Downloaded:", path)

        else:
            index = int(choice) - 1

            if not 0 <= index < len(archives):
                print("Invalid selection.")
                return

            path = download_month(
                username,
                archives[index],
            )

            print("\nDownload successful!")
            print("Saved to:", path)

    except Exception as error:
        logger.exception("Downloader CLI failed")
        print("\nError:", error)


if __name__ == "__main__":
    main()
