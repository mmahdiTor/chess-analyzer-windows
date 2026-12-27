"""Pure, GUI-free analysis logic for Chess Analyzer.

This module deliberately has no PySide6, python-chess or Stockfish imports so
classification, score conversion, statistics, the opening book and the
position cache can be unit-tested with fake engine results.

Depth policy (project rule, locked in this single place):
full-game analysis always scans every position at BASE_DEPTH and then
re-analyses only important positions at DEEP_DEPTH.  The single-position
depth selector in the UI is separate and never changes these values.
"""

import json
import math
import os
import sqlite3
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path

BASE_DEPTH = 15
DEEP_DEPTH = 21

MATE_BASE = 10000
MAX_MATE_DISTANCE = 1000

CATEGORIES = (
    "brilliant", "great", "best", "excellent", "good", "book",
    "inaccuracy", "mistake", "miss", "blunder",
)

CATEGORY_LABELS_FA = {
    "brilliant": "حرکت درخشان",
    "great": "حرکت عالی",
    "best": "بهترین حرکت",
    "excellent": "حرکت بسیار خوب",
    "good": "حرکت خوب",
    "book": "حرکت کتابی",
    "inaccuracy": "حرکت نادقیق",
    "mistake": "اشتباه",
    "miss": "از دست دادن برد",
    "blunder": "اشتباه فاحش",
}

# Legacy key used by older saved results.
_CATEGORY_ALIASES = {"missed_win": "miss"}


def normalize_category(category):
    category = str(category or "").lower()
    return _CATEGORY_ALIASES.get(category, category)


# ----------------------------------------------------------------------
# Score conversion
# ----------------------------------------------------------------------

def _mate_zero_sign(result):
    """Sign of a mate-in-0 result.

    ``mate == 0`` means the side to move is checkmated.  python-chess loses
    the sign in ``mate()`` (it returns 0 for both colours), but EngineService
    stores ``score`` with a large mate score, so the sign survives there:
    a negative score means White is mated, positive means Black is mated.
    """
    score = int((result or {}).get("score", 0) or 0)
    if score > 0:
        return 1
    if score < 0:
        return -1
    return 0


def chart_score(result):
    """Evaluation from White's point of view, for the graph (clamped)."""
    if not result:
        return 0
    mate = result.get("mate")
    if mate is not None:
        mate = int(mate)
        if mate == 0:
            return _mate_zero_sign(result) * MATE_BASE
        score = MATE_BASE - min(abs(mate), MAX_MATE_DISTANCE)
        return score if mate > 0 else -score
    return max(-2000, min(2000, int(result.get("score", 0) or 0)))


def score_for_player(result, is_white):
    """Evaluation from the given player's point of view (centipawn-like)."""
    if not result:
        return 0
    mate = result.get("mate")
    if mate is not None:
        mate = int(mate)
        if mate == 0:
            white_score = _mate_zero_sign(result) * MATE_BASE
            return white_score if is_white else -white_score
        mate_for_player = mate if is_white else -mate
        distance = min(abs(mate_for_player), MAX_MATE_DISTANCE)
        if mate_for_player > 0:
            return MATE_BASE - distance
        return -MATE_BASE + distance
    score = int(result.get("score", 0) or 0)
    return score if is_white else -score


def win_probability_from_cp(cp):
    """Chess.com-style win probability (percent) for a centipawn score."""
    cp = max(-1500, min(1500, float(cp)))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * cp)) - 1.0)


def white_win_probability(result):
    """Win probability percent for White from an engine result dict."""
    if not result:
        return 50.0
    mate = result.get("mate")
    if mate is not None:
        mate = int(mate)
        if mate > 0:
            return 100.0
        if mate < 0:
            return 0.0
        sign = _mate_zero_sign(result)
        if sign > 0:
            return 100.0
        if sign < 0:
            return 0.0
        return 50.0
    return win_probability_from_cp(result.get("score", 0) or 0)


def player_win_probability(result, is_white):
    white = white_win_probability(result)
    return white if is_white else 100.0 - white


# ----------------------------------------------------------------------
# Opening book (small built-in set, no external file needed)
# ----------------------------------------------------------------------
# Each line is a sequence of UCI moves from the starting position.  A move
# is a "book" move when the played prefix matches the start of a known line.
# This is intentionally compact and expandable: add lines here (or later
# load a Polyglot book) without touching classification code.

def _line(text):
    return tuple(text.split())


BOOK_LINES = (
    # Ruy Lopez
    _line("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6 c2c3 e8g8"),
    _line("e2e4 e7e5 g1f3 b8c6 f1b5 g8f6 e1g1 f6e4 d2d4 e4d6 b5c6 d7c6 d4e5 d6f5"),
    # Italian / Giuoco Piano
    _line("e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 c2c3 g8f6 d2d3 a7a6 e1g1 c5a7"),
    _line("e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 d2d3 f8c5 c2c3 a7a6"),
    # Scotch, Petrov, Philidor, Four Knights
    _line("e2e4 e7e5 g1f3 b8c6 d2d4 e5d4 f3d4 g8f6 b1c3 f8b4"),
    _line("e2e4 e7e5 g1f3 g8f6 f3e5 d7d6 e5f3 f6e4 d2d4 d6d5"),
    _line("e2e4 e7e5 g1f3 d7d6 d2d4 g8f6 b1c3 b8d7 f1c4 f8e7"),
    _line("e2e4 e7e5 g1f3 b8c6 b1c3 g8f6 f1b5 f8b4 e1g1 e8g8"),
    # King's Gambit / Vienna / Bishop's Opening
    _line("e2e4 e7e5 f2f4 e5f4 g1f3 g7g5 h2h4 g5g4 f3e5"),
    _line("e2e4 e7e5 b1c3 g8f6 f2f4 d7d5 f4e5 f6e4"),
    _line("e2e4 e7e5 f1c4 g8f6 d2d3 c7c6 g1f3 d7d5"),
    # Sicilian: Najdorf, Dragon, Classical, Sveshnikov, Alapin, Closed
    _line("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6"),
    _line("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 g7g6"),
    _line("e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g8f6 b1c3 d7d6"),
    _line("e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g8f6 b1c3 e7e5"),
    _line("e2e4 c7c5 c2c3 g8f6 e4e5 f6d5 d2d4 c5d4"),
    _line("e2e4 c7c5 b1c3 b8c6 g2g3 g7g6 f1g2 f8g7 d2d3 d7d6"),
    # French, Caro-Kann, Scandinavian, Pirc, Alekhine, Modern
    _line("e2e4 e7e6 d2d4 d7d5 b1c3 g8f6 e4e5 f6d7 f2f4 c7c5"),
    _line("e2e4 e7e6 d2d4 d7d5 b1d2 c7c5 e4d5 e6d5 g1f3 b8c6"),
    _line("e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3 d8b6"),
    _line("e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5 e4g3 f5g6"),
    _line("e2e4 c7c6 d2d4 d7d5 e4e5 c8f5 g1f3 e7e6 f1e2 g8e7"),
    _line("e2e4 d7d5 e4d5 d8d5 b1c3 d5a5 d2d4 g8f6 g1f3 c7c6"),
    _line("e2e4 d7d6 d2d4 g8f6 b1c3 g7g6 f2f4 f8g7 g1f3 e8g8"),
    _line("e2e4 g8f6 e4e5 f6d5 d2d4 d7d6 g1f3 d6e5 f3e5"),
    _line("e2e4 g7g6 d2d4 f8g7 b1c3 d7d6 f2f4 g8f6 g1f3 e8g8"),
    # Queen's Gambit family
    _line("d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 f8e7 e2e3 e8g8 g1f3 h7h6"),
    _line("d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 d5c4 a2a4 c8f5"),
    _line("d2d4 d7d5 c2c4 d5c4 g1f3 g8f6 e2e3 e7e6 f1c4 c7c5"),
    _line("d2d4 d7d5 c2c4 e7e6 g1f3 g8f6 b1c3 f8b4"),
    # London, Colle, Trompowsky
    _line("d2d4 d7d5 c1f4 g8f6 e2e3 e7e6 g1f3 c7c5 c2c3 b8c6"),
    _line("d2d4 g8f6 c1f4 d7d5 e2e3 e7e6 g1f3 c7c5 c2c3 b8c6"),
    _line("d2d4 d7d5 g1f3 g8f6 e2e3 e7e6 f1d3 c7c5 c2c3 b8c6"),
    _line("d2d4 g8f6 c1g5 e7e6 e2e4 h7h6 g5f6 d8f6"),
    # Indian defences
    _line("d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 e2e3 e8g8 f1d3 d7d5"),
    _line("d2d4 g8f6 c2c4 e7e6 g1f3 b7b6 g2g3 c8b7 f1g2 f8e7"),
    _line("d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 g1f3 e8g8"),
    _line("d2d4 g8f6 c2c4 e7e6 g1f3 c7c5 d4d5 e6d5 c4d5 d7d6"),
    _line("d2d4 g8f6 c2c4 c7c5 d4d5 b7b5 c4b5 a7a6"),
    _line("d2d4 g8f6 c2c4 e7e6 b1c3 c7c5 d4d5 e6d5 c4d5 d7d6 e2e4 g7g6"),
    # Catalan, English, Reti, King's Indian Attack
    _line("d2d4 g8f6 c2c4 e7e6 g2g3 d7d5 f1g2 f8e7 g1f3 e8g8"),
    _line("c2c4 e7e5 b1c3 g8f6 g1f3 b8c6 g2g3 d7d5"),
    _line("c2c4 c7c5 b1c3 b8c6 g2g3 g7g6 f1g2 f8g7"),
    _line("g1f3 d7d5 c2c4 d5c4 e2e3 g8f6 f1c4 e7e6"),
    _line("g1f3 g8f6 c2c4 e7e6 b1c3 d7d5 d2d4 f8e7"),
    _line("e2e4 e7e6 d2d3 d7d5 b1d2 g8f6 g1f3 c7c5 g2g3 b8c6 f1g2 f8e7"),
    # --- Expanded book (2026-12-26): more main lines & common sidelines ---
    # Ruy Lopez: Closed, Exchange, Berlin, Marshall move order, Steinitz
    _line("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 e8g8 c2c3 d7d6 h2h3 c6a5 b3c2 c7c5 d2d4 d8c7"),
    _line("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5c6 d7c6 e1g1 f7f6 d2d4 e5d4 f3d4 c6c5"),
    _line("e2e4 e7e5 g1f3 b8c6 f1b5 g8f6 e1g1 f6e4 f1e1 e4d6 b5c6 d7c6 d2d4 f8e7"),
    _line("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 d7d6 c2c3 g8f6 e1g1 f8e7"),
    _line("e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 d2d3 b7b5 a4b3 f8c5 c2c3 d7d6"),
    # Italian: Evans, Two Knights, Giuoco Pianissimo
    _line("e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 b2b4 c5b4 c2c3 b4a5 d2d4 e5d4"),
    _line("e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 f3g5 d7d5 e4d5 c6a5 c4b5 c7c6 d5c6 b7c6"),
    _line("e2e4 e7e5 g1f3 b8c6 f1c4 f8c5 d2d3 g8f6 c2c3 a7a6 b1d2 c5a7 e1g1 d7d6"),
    _line("e2e4 e7e5 g1f3 b8c6 d2d4 e5d4 f3d4 f8c5 c1e3 d8f6 c2c3 g8e7"),
    _line("e2e4 e7e5 g1f3 g8f6 d2d4 e5d4 e4e5 f6e4 d1d4 d7d5"),
    # Sicilian: Taimanov, Kan, Accelerated Dragon, Rossolimo, Moscow, Smith-Morra, Grand Prix
    _line("e2e4 c7c5 g1f3 e7e6 d2d4 c5d4 f3d4 b8c6 b1c3 d8c7"),
    _line("e2e4 c7c5 g1f3 e7e6 d2d4 c5d4 f3d4 a7a6 f1d3 g8f6 e1g1 d7d6"),
    _line("e2e4 c7c5 g1f3 b8c6 d2d4 c5d4 f3d4 g7g6 c2c4 f8g7 c1e3 g8f6 b1c3 e8g8"),
    _line("e2e4 c7c5 g1f3 b8c6 f1b5 g7g6 e1g1 f8g7 c2c3 g8f6 f1e1 e8g8"),
    _line("e2e4 c7c5 g1f3 d7d6 f1b5 c8d7 b5d7 d8d7 c2c4 b8c6"),
    _line("e2e4 c7c5 d2d4 c5d4 c2c3 d4c3 b1c3 b8c6 g1f3 d7d6 f1c4 e7e6"),
    _line("e2e4 c7c5 b1c3 b8c6 f2f4 g7g6 g1f3 f8g7 f1b5 e7e6"),
    _line("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 a7a6 c1e3 e7e5 d4b3 c8e6"),
    _line("e2e4 c7c5 g1f3 d7d6 d2d4 c5d4 f3d4 g8f6 b1c3 g7g6 c1e3 f8g7 f2f3 e8g8"),
    # French: Winawer, Tarrasch, Exchange, Advance
    _line("e2e4 e7e6 d2d4 d7d5 b1c3 f8b4 e4e5 c7c5 a2a3 b4c3 b2c3 g8e7"),
    _line("e2e4 e7e6 d2d4 d7d5 b1d2 g8f6 e4e5 f6d7 f1d3 c7c5 c2c3 b8c6"),
    _line("e2e4 e7e6 d2d4 d7d5 e4d5 e6d5 g1f3 g8f6 f1d3 f8d6 e1g1 e8g8"),
    _line("e2e4 e7e6 d2d4 d7d5 e4e5 c7c5 c2c3 b8c6 g1f3 d8b6 a2a3 g8h6"),
    # Caro-Kann: Classical, Advance, Panov, Fantasy
    _line("e2e4 c7c6 d2d4 d7d5 b1c3 d5e4 c3e4 c8f5 e4g3 f5g6 h2h4 h7h6 g1f3 b8d7"),
    _line("e2e4 c7c6 d2d4 d7d5 e4e5 c8f5 g1f3 e7e6 f1e2 b8d7 e1g1 g8e7"),
    _line("e2e4 c7c6 d2d4 d7d5 e4d5 c6d5 c2c4 g8f6 b1c3 e7e6 g1f3 f8b4"),
    _line("e2e4 c7c6 f2f3 d7d5 b1c3 e7e6 e4d5"),
    # Scandinavian / Pirc / Modern / Alekhine sidelines
    _line("e2e4 d7d5 e4d5 g8f6 d2d4 f6d5 g1f3 g7g6 f1c4 d5b6"),
    _line("e2e4 d7d6 d2d4 g8f6 b1c3 g7g6 c1e3 f8g7 d1d2 c7c6 f2f3 b7b5"),
    _line("e2e4 g7g6 d2d4 f8g7 b1c3 d7d6 g1f3 g8f6 f1c4 e8g8"),
    _line("e2e4 g8f6 e4e5 f6d5 c2c4 d5b6 c4c5 b6d5 b1c3 e7e6"),
    # Queen's Gambit: Orthodox, Semi-Slav, Slav main, QGA, Ragozin, Vienna
    _line("d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 c1g5 b8d7 e2e3 f8e7 g1f3 e8g8"),
    _line("d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 b1c3 e7e6 e2e3 b8d7 f1d3 d5c4"),
    _line("d2d4 d7d5 c2c4 c7c6 g1f3 g8f6 e2e3 c8f5 b1c3 e7e6 f3h4"),
    _line("d2d4 d7d5 c2c4 d5c4 e2e3 g8f6 f1c4 e7e6 g1f3 c7c5 e1g1 a7a6"),
    _line("d2d4 g8f6 c2c4 e7e6 g1f3 d7d5 b1c3 f8b4 c1g5 h7h6 g5f6 d8f6"),
    _line("d2d4 d7d5 c2c4 e7e6 b1c3 g8f6 g1f3 d5c4 e2e4 f8b4"),
    _line("d2d4 d7d5 c1f4 c7c5 e2e3 b8c6 g1f3 c5d4 e3d4"),
    _line("d2d4 d7d5 g1f3 g8f6 c2c4 e7e6 g2g3 f8e7 f1g2 e8g8 e1g1"),
    # London / Jobava / Colle sidelines
    _line("d2d4 g8f6 c1f4 g7g6 e2e3 f8g7 g1f3 e8g8 f1e2 d7d6 e1g1"),
    _line("d2d4 d7d5 b1c3 g8f6 c1f4 e7e6 e2e3 f8e7 g1f3 e8g8"),
    _line("d2d4 g8f6 g1f3 d7d5 e2e3 e7e6 b2b3 f8e7 c1b2 e8g8"),
    # Nimzo / Queen's Indian / Bogo / KID / Grunfeld / Benoni / Benko / Dutch
    _line("d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 d1c2 e8g8 a2a3 b4c3 c2c3 b7b6"),
    _line("d2d4 g8f6 c2c4 e7e6 b1c3 f8b4 e2e3 c7c5 f1d3 b8c6 g1f3"),
    _line("d2d4 g8f6 c2c4 e7e6 g1f3 b7b6 g2g3 c8a6 b2b3 f8b4 c1d2 b4e7"),
    _line("d2d4 g8f6 c2c4 e7e6 g1f3 f8b4 c1d2 b4d2 d1d2 b7b6 g2g3 c8b7"),
    _line("d2d4 g8f6 c2c4 g7g6 b1c3 f8g7 e2e4 d7d6 f2f4 e8g8 g1f3 c7c5"),
    _line("d2d4 g8f6 c2c4 g7g6 b1c3 d7d5 c4d5 f6d5 e2e4 d5c3 b2c3 f8g7"),
    _line("d2d4 g8f6 c2c4 c7c5 d4d5 e7e6 b1c3 e6d5 c4d5 d7d6 e2e4 g7g6 f2f4 f8g7"),
    _line("d2d4 g8f6 c2c4 c7c5 d4d5 b7b5 c4b5 a7a6 b5a6 c8a6 b1c3 d7d6"),
    _line("d2d4 f7f5 g2g3 g8f6 f1g2 e7e6 c2c4 d7d5 g1f3 c7c6"),
    _line("d2d4 f7f5 c2c4 g8f6 g2g3 e7e6 f1g2 d7d5 g1f3 c7c6"),
    # Catalan / English / Reti sidelines
    _line("d2d4 g8f6 c2c4 e7e6 g2g3 d7d5 f1g2 d5c4 g1f3 b8c6 e1g1 a8b8"),
    _line("c2c4 g8f6 b1c3 e7e6 e2e4 d7d5 e4e5 d5d4"),
    _line("c2c4 e7e6 b1c3 d7d5 d2d4 g8f6 g1f3 f8e7"),
    _line("g1f3 d7d5 g2g3 c7c6 f1g2 g8f6 e1g1 c8f5"),
    _line("g1f3 g8f6 c2c4 c7c6 b1c3 d7d5 e2e3 e7e6"),
)

_BOOK_PREFIXES = set()
for _book_line in BOOK_LINES:
    for _end in range(1, len(_book_line) + 1):
        _BOOK_PREFIXES.add(_book_line[:_end])


def is_book_move(moves_uci, index):
    """True when the move at ``index`` still follows a known opening line."""
    if index < 0 or index >= len(moves_uci):
        return False
    return tuple(moves_uci[: index + 1]) in _BOOK_PREFIXES


# ----------------------------------------------------------------------
# Classification (context-aware, win-probability based)
# ----------------------------------------------------------------------

def is_missed_win(before_wp, after_wp, before_mate_for_player=None,
                  after_mate_for_player=None, is_best=False):
    """A winning position was let slip (Miss)."""
    if is_best:
        return False
    if before_mate_for_player is not None and before_mate_for_player > 0:
        # Had a forced mate; still mating or still clearly winning is fine.
        if after_mate_for_player is not None and after_mate_for_player > 0:
            return False
        return after_wp < 85.0
    return before_wp >= 85.0 and after_wp <= 65.0 and (before_wp - after_wp) >= 20.0


def classify_move(*, wp_loss, is_best, sacrifice=0, missed_win=False,
                  is_book=False, before_wp=50.0, after_wp=50.0,
                  best_gap_wp=None, played_is_second=False,
                  second_gap_wp=None):
    """Return (category, Persian label).

    ``wp_loss`` is the win-probability loss in percentage points, which is
    what makes the judgement context-aware: losing 200cp in an already lost
    or already won position barely moves the win probability and is not a
    blunder, while the same 200cp near equality is serious.

    ``best_gap_wp`` is how much better the engine's best move is than the
    second line (only known when MultiPV was requested); a large gap means
    the best move was effectively the only good move, i.e. Great.
    """
    if is_book:
        category = "book"
    elif missed_win:
        category = "miss"
    elif sacrifice >= 200 and wp_loss <= 5.0 and after_wp >= 35.0:
        category = "brilliant"
    elif is_best and best_gap_wp is not None and best_gap_wp >= 15.0 \
            and 5.0 < before_wp < 97.0:
        # The only move that keeps the position: Great, not just Best.
        category = "great"
    elif is_best:
        category = "best"
    elif wp_loss <= 2.0 and played_is_second \
            and second_gap_wp is not None and second_gap_wp >= 15.0:
        # Near-best move while every other alternative loses: Great.
        category = "great"
    elif wp_loss <= 2.0:
        category = "excellent"
    elif wp_loss <= 5.0:
        category = "good"
    elif wp_loss <= 10.0:
        category = "inaccuracy"
    elif wp_loss <= 20.0:
        category = "mistake"
    else:
        category = "blunder"
    return category, CATEGORY_LABELS_FA[category]


def explanation_fa(category, *, san="", best_move="", wp_loss=0.0,
                   before_wp=50.0, after_wp=50.0, sacrifice=0):
    """Short Persian explanation of why a move got its category."""
    category = normalize_category(category)
    best_text = f" بهترین حرکت موتور «{best_move}» بود." if best_move else ""
    if category == "book":
        return "این حرکت هنوز در مسیر شناخته‌شده گشایش است و حرکت کتابی حساب می‌شود."
    if category == "brilliant":
        return (f"قربانی تاکتیکی موفقی است؛ مهره‌ای به ارزش تقریبی {int(sacrifice)} "
                "سانتی‌پاون در معرض گرفتن قرار گرفت ولی وضعیت همچنان خوب ماند.")
    if category == "great":
        return ("تقریباً تنها حرکت خوب این موقعیت بود؛ بقیه گزینه‌ها وضعیت را "
                "به‌طور محسوسی بدتر می‌کردند.")
    if category == "best":
        return "دقیقاً همان حرکتی است که موتور به‌عنوان بهترین گزینه پیشنهاد می‌کند."
    if category == "miss":
        return (f"شانس برد از حدود {before_wp:.0f}٪ به {after_wp:.0f}٪ رسید و "
                f"فرصت برنده‌شدن از دست رفت.{best_text}")
    if category in ("excellent", "good"):
        return (f"حرکت سالمی است و شانس برد فقط حدود {wp_loss:.1f} واحد درصد "
                f"کم شد.{best_text}")
    if category == "inaccuracy":
        return (f"کمی نادقیق بود و شانس برد حدود {wp_loss:.1f} واحد درصد "
                f"کم شد.{best_text}")
    if category == "mistake":
        return (f"اشتباه مهمی بود؛ شانس برد از حدود {before_wp:.0f}٪ به "
                f"{after_wp:.0f}٪ رسید.{best_text}")
    if category == "blunder":
        return (f"اشتباه فاحش بود؛ شانس برد از حدود {before_wp:.0f}٪ به "
                f"{after_wp:.0f}٪ سقوط کرد.{best_text}")
    return "دسته‌بندی این حرکت بر اساس تغییر شانس برد انجام شده است."


# ----------------------------------------------------------------------
# Statistics / accuracy
# ----------------------------------------------------------------------

def move_accuracy(wp_loss):
    """Chess.com-style single-move accuracy from win-probability loss."""
    wp_loss = max(0.0, float(wp_loss or 0.0))
    value = 103.1668 * math.exp(-0.04354 * wp_loss) - 3.1669
    return max(0.0, min(100.0, value))


def summarize_reviews(reviews):
    """Counts (all categories, zero-filled) and per-colour accuracy.

    ``reviews`` items need ``category``, ``player_color`` and, when
    available, ``wp_loss``.  Book moves are excluded from accuracy, as on
    Chess.com.
    """
    counts = {category: 0 for category in CATEGORIES}
    color_counts = {
        "white": {category: 0 for category in CATEGORIES},
        "black": {category: 0 for category in CATEGORIES},
    }
    accuracy_values = {"white": [], "black": []}

    for review in reviews or []:
        if not review:
            continue
        category = normalize_category(review.get("category"))
        if category not in counts:
            continue
        color = review.get("player_color")
        counts[category] += 1
        if color in color_counts:
            color_counts[color][category] += 1
            if category != "book":
                accuracy_values[color].append(
                    move_accuracy(review.get("wp_loss", 0.0))
                )

    def _average(values):
        if not values:
            return 100
        return max(0, min(100, round(sum(values) / len(values))))

    white_accuracy = _average(accuracy_values["white"])
    black_accuracy = _average(accuracy_values["black"])
    all_values = accuracy_values["white"] + accuracy_values["black"]
    return {
        "counts": counts,
        "color_counts": color_counts,
        "white_accuracy": white_accuracy,
        "black_accuracy": black_accuracy,
        "estimated_quality": _average(all_values),
        "total_moves": sum(counts.values()),
    }


# ----------------------------------------------------------------------
# Position cache
# ----------------------------------------------------------------------

class PositionCache:
    """Thread-safe LRU cache of engine results keyed by position.

    Entries are stored per (position, depth, multipv).  An exact-depth
    entry is preferred so a warm cache reproduces the same analysis as a
    cold one (the depth-15 scan must not silently become depth-21 just
    because a deep result exists); a deeper/wider entry only serves a
    shallower request when no exact entry exists.  Keys are supplied by
    the caller (normally a FEN-derived key capturing repetition state).
    """

    def __init__(self, max_entries=4000):
        self.max_entries = max(1, int(max_entries))
        self._entries = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def _entry_key(key, depth, multipv):
        return (key, int(depth), int(multipv))

    def get(self, key, depth, multipv=1):
        with self._lock:
            exact = self._entries.get(self._entry_key(key, depth, multipv))
            if exact is not None:
                self._entries.move_to_end(self._entry_key(key, depth, multipv))
                self.hits += 1
                return [dict(result) for result in exact[:multipv]]
            # Fall back to the shallowest sufficient deeper/wider entry.
            best = None
            for (entry_key, stored_depth, stored_multipv), results in \
                    self._entries.items():
                if entry_key != key:
                    continue
                if stored_depth < depth or stored_multipv < multipv:
                    continue
                rank = (stored_depth, stored_multipv)
                if best is None or rank < best[0]:
                    best = (rank, (entry_key, stored_depth, stored_multipv),
                            results)
            if best is None:
                self.misses += 1
                return None
            self._entries.move_to_end(best[1])
            self.hits += 1
            return [dict(result) for result in best[2][:multipv]]

    def put(self, key, depth, multipv, results):
        if not results:
            return
        with self._lock:
            entry_key = self._entry_key(key, depth, multipv)
            self._entries[entry_key] = [dict(result) for result in results]
            self._entries.move_to_end(entry_key)
            while len(self._entries) > self.max_entries:
                self._entries.popitem(last=False)

    def stats(self):
        with self._lock:
            return {
                "entries": len(self._entries),
                "hits": self.hits,
                "misses": self.misses,
            }

    def clear(self):
        with self._lock:
            self._entries.clear()
            self.hits = 0
            self.misses = 0


def default_position_cache_path():
    """Per-user on-disk cache location (never inside the project folder).

    ``CHESS_ANALYZER_CACHE_DIR`` overrides the directory (used by tests).
    """
    override = os.environ.get("CHESS_ANALYZER_CACHE_DIR")
    if override:
        return Path(override) / "position_cache.sqlite3"
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "ChessAnalyzer" / "position_cache.sqlite3"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "ChessAnalyzer" / "position_cache.sqlite3"
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "chess-analyzer" / "position_cache.sqlite3"


class DiskPositionCache(PositionCache):
    """Position cache persisted on disk across games and sessions.

    Identical results to the in-memory cache, just remembered: an entry is
    keyed by position + repetition state and namespaced by the engine
    binary fingerprint, so replacing/upgrading Stockfish automatically
    stops serving results produced by the old engine.  A deeper or
    wider (MultiPV) entry serves shallower requests, exactly like the
    in-memory cache.  Any disk problem (missing folder, corrupt file,
    locked database) silently degrades to memory-only caching; analysis
    never fails because of the cache.
    """

    def __init__(self, path=None, namespace="default", max_entries=20000,
                 memory_entries=4000):
        super().__init__(max_entries=memory_entries)
        self.path = Path(path) if path else default_position_cache_path()
        self.namespace = str(namespace or "default")
        self.max_disk_entries = max(100, int(max_entries))
        self.disk_hits = 0
        self._conn = None
        self._open()

    # -- storage -----------------------------------------------------
    def _open(self):
        conn = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self.path), check_same_thread=False,
                                   timeout=5.0)
            conn.execute(
                "CREATE TABLE IF NOT EXISTS entries ("
                " namespace TEXT NOT NULL,"
                " cache_key TEXT NOT NULL,"
                " depth INTEGER NOT NULL,"
                " multipv INTEGER NOT NULL,"
                " results TEXT NOT NULL,"
                " last_used REAL NOT NULL,"
                " PRIMARY KEY (namespace, cache_key, depth, multipv))"
            )
            conn.commit()
            self._conn = conn
        except Exception:
            # Close the failed connection first: on Windows an open
            # sqlite handle locks the file and blocks moving it aside.
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
            # Corrupt/unwritable cache file: move it aside once and retry.
            try:
                if self.path.exists():
                    aside = self.path.with_name(
                        self.path.name + ".corrupt-" + str(int(time.time()))
                    )
                    self.path.replace(aside)
                    conn = sqlite3.connect(str(self.path),
                                           check_same_thread=False, timeout=5.0)
                    conn.execute(
                        "CREATE TABLE IF NOT EXISTS entries ("
                        " namespace TEXT NOT NULL, cache_key TEXT NOT NULL,"
                        " depth INTEGER NOT NULL, multipv INTEGER NOT NULL,"
                        " results TEXT NOT NULL, last_used REAL NOT NULL,"
                        " PRIMARY KEY (namespace, cache_key, depth, multipv))"
                    )
                    conn.commit()
                    self._conn = conn
                    return
            except Exception:
                pass
            self._conn = None

    @staticmethod
    def _serialize_key(key):
        return json.dumps(key, ensure_ascii=False, separators=(",", ":"))

    def _disk_get(self, key, depth, multipv):
        if self._conn is None:
            return None
        try:
            with self._lock:
                row = self._conn.execute(
                    "SELECT depth, multipv, results FROM entries"
                    " WHERE namespace=? AND cache_key=?"
                    " AND depth>=? AND multipv>=?"
                    " ORDER BY (depth=?) DESC, (multipv=?) DESC,"
                    " depth ASC, multipv ASC LIMIT 1",
                    (self.namespace, self._serialize_key(key),
                     int(depth), int(multipv), int(depth), int(multipv)),
                ).fetchone()
                if row is None:
                    return None
                stored_depth, stored_multipv, payload = row
                results = json.loads(payload)
                self._conn.execute(
                    "UPDATE entries SET last_used=? WHERE namespace=?"
                    " AND cache_key=? AND depth=? AND multipv=?",
                    (time.time(), self.namespace, self._serialize_key(key),
                     stored_depth, stored_multipv),
                )
                self._conn.commit()
            if not isinstance(results, list) or not results:
                return None
            return stored_depth, stored_multipv, results
        except Exception:
            return None

    def _disk_put(self, key, depth, multipv, results):
        if self._conn is None:
            return
        try:
            payload = json.dumps(results, ensure_ascii=False)
            with self._lock:
                self._conn.execute(
                    "INSERT OR REPLACE INTO entries"
                    " (namespace, cache_key, depth, multipv, results, last_used)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (self.namespace, self._serialize_key(key), int(depth),
                     int(multipv), payload, time.time()),
                )
                count = self._conn.execute(
                    "SELECT COUNT(*) FROM entries WHERE namespace=?",
                    (self.namespace,),
                ).fetchone()[0]
                excess = count - self.max_disk_entries
                if excess > 0:
                    self._conn.execute(
                        "DELETE FROM entries WHERE rowid IN"
                        " (SELECT rowid FROM entries WHERE namespace=?"
                        "  ORDER BY last_used ASC LIMIT ?)",
                        (self.namespace, excess),
                    )
                self._conn.commit()
        except Exception:
            # Cache write failures must never break analysis.
            pass

    # -- PositionCache API -------------------------------------------
    def get(self, key, depth, multipv=1):
        cached = super().get(key, depth, multipv)
        if cached is not None:
            return cached
        found = self._disk_get(key, depth, multipv)
        if found is None:
            return None
        stored_depth, stored_multipv, results = found
        # Promote into memory; fix the miss super().get() just counted.
        super().put(key, stored_depth, stored_multipv, results)
        with self._lock:
            self.misses = max(0, self.misses - 1)
            self.hits += 1
            self.disk_hits += 1
        return [dict(result) for result in results[:multipv]]

    def put(self, key, depth, multipv, results):
        if not results:
            return
        super().put(key, depth, multipv, results)
        self._disk_put(key, depth, multipv,
                       [dict(result) for result in results])

    def stats(self):
        stats = super().stats()
        disk_entries = None
        if self._conn is not None:
            try:
                with self._lock:
                    disk_entries = self._conn.execute(
                        "SELECT COUNT(*) FROM entries WHERE namespace=?",
                        (self.namespace,),
                    ).fetchone()[0]
            except Exception:
                disk_entries = None
        if disk_entries is not None:
            stats["entries"] = disk_entries
        stats["disk_entries"] = disk_entries
        stats["disk_hits"] = self.disk_hits
        stats["disk_path"] = str(self.path)
        return stats

    def clear(self):
        super().clear()
        self.disk_hits = 0
        if self._conn is not None:
            try:
                with self._lock:
                    self._conn.execute(
                        "DELETE FROM entries WHERE namespace=?",
                        (self.namespace,),
                    )
                    self._conn.commit()
            except Exception:
                pass

    def close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
