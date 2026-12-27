import logging
import math
import time

import chess

from PySide6.QtCore import QThread, Signal, QPointF, Qt
from PySide6.QtWidgets import QWidget, QSizePolicy
from PySide6.QtGui import (
    QPainter,
    QPen,
    QColor,
    QFont,
    QBrush,
    QPainterPath,
)

from engine.engine_service import AnalysisCancelled, EngineService
from ui.i18n import classification_name, explanation_text, tr
from ui.analysis_logic import (
    BASE_DEPTH,
    DEEP_DEPTH,
    PositionCache,
    chart_score,
    classify_move,
    is_book_move,
    is_missed_win,
    player_win_probability,
    score_for_player,
    summarize_reviews,
)

logger = logging.getLogger(__name__)

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 0,
}


class FullGameAnalysisWorker(QThread):
    """Adaptive analysis of a complete PGN game.

    1) Analyse every position at BASE_DEPTH (15), MultiPV=1.
    2) Detect important moves from the complete scan.
    3) Re-analyse only unique important positions at DEEP_DEPTH (21);
       positions before an important move use MultiPV=3 so classification
       can judge whether the best move was the only good move (Great).
    4) Classify moves with context-aware win-probability logic.

    The depth policy is locked in ui/analysis_logic.py; the ``depth`` and
    ``profile`` arguments are kept only for call-site compatibility.
    """

    progress_changed = Signal(int)
    # Emits (translation_key, kwargs) so the UI renders the phase in the
    # current language; plain strings are still accepted by the UI.
    phase_changed = Signal(object)
    position_ready = Signal(int, object)
    move_review_ready = Signal(object)
    result_ready = Signal(object)
    error_occurred = Signal(str)
    cancelled = Signal()

    # Kept for compatibility with older code/tests.
    MATE_BASE = 10000
    MAX_MATE_DISTANCE = 1000

    # Only the critical-move sensitivity remains configurable; the old
    # scan_time/deep_time/max_depth fields were dead and have been removed.
    PROFILES = {
        "fast": {"label_key": "profile_fast", "critical_wp_loss": 14.0},
        "standard": {"label_key": "profile_standard", "critical_wp_loss": 10.0},
        "deep": {"label_key": "profile_deep", "critical_wp_loss": 8.0},
    }

    def __init__(self, game, depth=BASE_DEPTH, profile="standard",
                 engine_settings=None, shared_engine=None, cache=None,
                 engine_factory=None, lang="fa"):
        super().__init__()
        self.game = game
        # Locked policy: full-game analysis is always 15 -> 21.
        self.depth = BASE_DEPTH
        self.deep_depth = DEEP_DEPTH
        self.profile_name = profile if profile in self.PROFILES else "standard"
        self.profile = dict(self.PROFILES[self.profile_name])
        self.engine_settings = dict(engine_settings or {})
        self.shared_engine = shared_engine
        self.cache = cache if cache is not None else PositionCache()
        self._engine_factory = engine_factory
        self._engine = None
        self._owns_engine = False
        self.lang = lang

    # --------------------------------------------------
    # Helpers (thin wrappers over ui.analysis_logic)
    # --------------------------------------------------

    @classmethod
    def _score_for_player(cls, result, color):
        return score_for_player(result, color == chess.WHITE)

    @staticmethod
    def _chart_score(result):
        return chart_score(result)

    @staticmethod
    def _captured_piece(board, move):
        piece = board.piece_at(move.to_square)
        if board.is_en_passant(move):
            return chess.Piece(chess.PAWN, not board.turn)
        return piece

    @staticmethod
    def _sacrifice_candidate(board_after, move, mover, captured_piece):
        moved_piece = board_after.piece_at(move.to_square)
        if moved_piece is None or moved_piece.piece_type == chess.KING:
            return 0
        moved_value = PIECE_VALUES.get(moved_piece.piece_type, 0)
        captured_value = (
            PIECE_VALUES.get(captured_piece.piece_type, 0)
            if captured_piece else 0
        )
        if moved_value < 200 or moved_value <= captured_value:
            return 0
        attacked = board_after.is_attacked_by(not mover, move.to_square)
        defended = board_after.is_attacked_by(mover, move.to_square)
        if attacked and not defended:
            return moved_value - captured_value
        return 0

    @staticmethod
    def _safe_best_move(result):
        if not result:
            return None, None
        best_move = result.get("best_move")
        best_uci = result.get("best_move_uci") or best_move
        return best_move, best_uci

    @staticmethod
    def _classify(loss, is_best, sacrifice, missed_win):
        # Legacy helper kept for compatibility; the pipeline itself uses
        # win-probability classification from ui.analysis_logic.
        wp_loss = min(100.0, max(0.0, float(loss)) / 10.0)
        return classify_move(
            wp_loss=wp_loss, is_best=is_best, sacrifice=sacrifice,
            missed_win=missed_win,
        )

    def cancel(self):
        """Request cancellation; also stops a search already in progress."""
        self.requestInterruption()
        if self.shared_engine is not None:
            self.shared_engine.request_stop()
        elif self._engine is not None:
            self._engine.request_stop()

    def _cancelled(self):
        if self.isInterruptionRequested():
            self.cancelled.emit()
            return True
        return False

    def _get_engine(self):
        if self._engine is not None:
            return self._engine
        if self.shared_engine is not None:
            self._engine = self.shared_engine.get()
            self._owns_engine = False
        elif self._engine_factory is not None:
            self._engine = self._engine_factory()
            self._owns_engine = True
        else:
            self._engine = EngineService()
            self._owns_engine = True
        return self._engine

    @staticmethod
    def _cache_key(board):
        # Position identity plus repetition state: the same diagram with a
        # different repetition history can evaluate differently.
        fen_parts = board.fen().split()
        base = " ".join(fen_parts[:4])
        repetitions = 0
        try:
            repetitions = sum(
                1 for _ in range(3) if board.is_repetition(2)
            ) if board.is_repetition(2) else 0
        except Exception:
            repetitions = 0
        return (base, repetitions)

    def _analyse_position(self, engine, board, depth, multipv):
        key = self._cache_key(board)
        cached = self.cache.get(key, depth, multipv)
        if cached is not None:
            return cached
        result = engine.analyze(
            board, depth=depth, multipv=multipv, time_limit=None,
        )
        if result:
            self.cache.put(key, depth, multipv, result)
        return result

    @staticmethod
    def _mate_for_player(result, is_white):
        mate = (result or {}).get("mate")
        if mate is None:
            return None
        mate = int(mate)
        if mate == 0:
            # Mated side is the side to move in that position; the sign is
            # preserved in the score (see analysis_logic._mate_zero_sign).
            score = int(result.get("score", 0) or 0)
            white_mated = score < 0
            return 0 if white_mated == is_white else 1
        return mate if is_white else -mate

    # --------------------------------------------------
    # Analysis pipeline
    # --------------------------------------------------

    def run(self):
        started_at = time.monotonic()
        try:
            engine = self._get_engine()
            board = self.game.board()
            moves = list(self.game.mainline_moves())
            moves_uci = [move.uci() for move in moves]
            total_positions = len(moves) + 1

            # Snapshots keep the move stack so repetition history survives.
            boards = [board.copy()]
            for index, move in enumerate(moves):
                if move not in board.legal_moves:
                    raise RuntimeError(
                        tr("illegal_pgn_move", self.lang, number=index + 1)
                    )
                board.push(move)
                boards.append(board.copy())

            # Stage 1: scan every position, one line each.
            shallow = [None] * total_positions
            for position_index, position_board in enumerate(boards):
                if self._cancelled():
                    return
                result = self._analyse_position(
                    engine, position_board, self.depth, multipv=1,
                )
                if not result:
                    raise RuntimeError(
                        tr("engine_no_position_result", self.lang,
                           position=position_index)
                    )
                shallow[position_index] = result
                self.position_ready.emit(position_index, result)
                percent = int(60 * (position_index + 1) / max(1, total_positions))
                self.phase_changed.emit(("phase1", {
                    "depth": self.depth, "position": position_index + 1,
                    "total": total_positions, "percent": percent,
                }))
                self.progress_changed.emit(percent)

            # Stage 2: identify moves that deserve a deeper look.
            self.phase_changed.emit(("phase2", {}))
            critical_moves = {}
            critical_positions = set()
            move_metadata = []
            book_flags = [is_book_move(moves_uci, i) for i in range(len(moves))]

            for index, move in enumerate(moves):
                if self._cancelled():
                    return
                mover = boards[index].turn
                is_white = mover == chess.WHITE
                before = shallow[index][0]
                after = shallow[index + 1][0]
                before_player = self._score_for_player(before, mover)
                after_player = self._score_for_player(after, mover)
                loss = max(0, before_player - after_player)
                before_wp = player_win_probability(before, is_white)
                after_wp = player_win_probability(after, is_white)
                wp_loss = max(0.0, before_wp - after_wp)
                reasons = []

                if wp_loss >= self.profile["critical_wp_loss"]:
                    reasons.append(tr("reason_wp_loss", self.lang))
                if is_missed_win(
                    before_wp, after_wp,
                    self._mate_for_player(before, is_white),
                    self._mate_for_player(after, is_white),
                ):
                    reasons.append(tr("reason_missed_win", self.lang))
                # Mate outcome changes matter; mere mate-distance changes
                # inside a forced mate no longer trigger the deep pass.
                before_mate = self._mate_for_player(before, is_white)
                after_mate = self._mate_for_player(after, is_white)
                def _mate_state(value):
                    if value is None:
                        return "none"
                    return "mating" if value > 0 else "mated"
                if _mate_state(before_mate) != _mate_state(after_mate):
                    reasons.append(tr("reason_mate_change", self.lang))

                captured = self._captured_piece(boards[index], move)
                sacrifice = self._sacrifice_candidate(
                    boards[index + 1], move, mover, captured
                )
                if sacrifice >= 200 and wp_loss <= 10.0:
                    reasons.append(tr("reason_sacrifice", self.lang))
                is_tactical = bool(
                    captured or move.promotion or boards[index + 1].is_check()
                )
                if is_tactical and wp_loss >= 8.0:
                    reasons.append(tr("reason_tactical", self.lang))

                metadata = {
                    "before_player_score": before_player,
                    "after_player_score": after_player,
                    "before_wp": before_wp,
                    "after_wp": after_wp,
                    "scan_loss": loss,
                    "scan_wp_loss": wp_loss,
                    "reasons": reasons,
                    "sacrifice_candidate": sacrifice,
                    "captured_piece": captured,
                }
                move_metadata.append(metadata)

                # A book move whose successor is also book needs no deep
                # pass: its classification is "book" regardless of the
                # engine lines, and the following position is judged as
                # part of the next book move.  The last book move is kept
                # eligible because the position after it is the "before"
                # position of the first non-book move.
                book_internal = book_flags[index] and (
                    index + 1 < len(moves) and book_flags[index + 1]
                )
                if reasons and not book_internal:
                    critical_moves[index] = metadata
                    critical_positions.add(index)
                    critical_positions.add(index + 1)

            # Stage 3: deep-analyse only unique important positions.
            refined = {}
            sorted_critical = sorted(critical_positions)
            for deep_index, position_index in enumerate(sorted_critical):
                if self._cancelled():
                    return
                # MultiPV=3 only before an important non-book move, where
                # the gap between lines is actually used for Great
                # classification.  Before a book move the extra lines are
                # never read (classification is "book"), and MultiPV=1
                # gives the strongest single line for the graph/next move.
                multipv = 3 if (
                    position_index in critical_moves
                    and not book_flags[position_index]
                ) else 1
                deep_result = self._analyse_position(
                    engine, boards[position_index],
                    self.deep_depth, multipv=multipv,
                )
                if deep_result:
                    refined[position_index] = deep_result
                    self.position_ready.emit(position_index, deep_result)
                percent = 60 + int(
                    35 * (deep_index + 1) / max(1, len(sorted_critical))
                )
                self.phase_changed.emit(("phase3", {
                    "depth": self.deep_depth, "position": deep_index + 1,
                    "total": len(sorted_critical), "percent": percent,
                }))
                self.progress_changed.emit(percent)

            # Stage 4: final classification.
            self.phase_changed.emit(("phase4", {}))
            final_positions = [
                refined.get(i, shallow[i]) for i in range(total_positions)
            ]
            evaluations = [self._chart_score(r[0]) for r in final_positions]
            move_reviews = []
            total_moves = len(moves)

            for index, move in enumerate(moves):
                if self._cancelled():
                    return
                mover = boards[index].turn
                is_white = mover == chess.WHITE
                mover_name = tr("white" if is_white else "black", self.lang)
                before_results = final_positions[index]
                after_results = final_positions[index + 1]
                best_before = before_results[0]
                after_best = after_results[0]
                best_move, best_uci = self._safe_best_move(best_before)
                is_best = bool(best_uci and best_uci == move.uci())

                before_player = self._score_for_player(best_before, mover)
                after_player = self._score_for_player(after_best, mover)
                loss = min(20000, max(0, before_player - after_player))
                before_wp = player_win_probability(best_before, is_white)
                after_wp = player_win_probability(after_best, is_white)
                wp_loss = max(0.0, before_wp - after_wp)

                # Gap between engine lines (only when MultiPV was run).
                best_gap_wp = None
                second_gap_wp = None
                played_is_second = False
                if len(before_results) >= 2:
                    second_wp = player_win_probability(before_results[1], is_white)
                    best_gap_wp = max(0.0, before_wp - second_wp)
                    second_uci = before_results[1].get("best_move_uci")
                    played_is_second = bool(second_uci and second_uci == move.uci())
                if len(before_results) >= 3:
                    second_wp = player_win_probability(before_results[1], is_white)
                    third_wp = player_win_probability(before_results[2], is_white)
                    second_gap_wp = max(0.0, second_wp - third_wp)

                captured = move_metadata[index]["captured_piece"]
                sacrifice = max(
                    move_metadata[index]["sacrifice_candidate"],
                    self._sacrifice_candidate(
                        boards[index + 1], move, mover, captured
                    ),
                )
                missed = is_missed_win(
                    before_wp, after_wp,
                    self._mate_for_player(best_before, is_white),
                    self._mate_for_player(after_best, is_white),
                    is_best=is_best,
                )
                book = book_flags[index]
                category, label = classify_move(
                    wp_loss=wp_loss, is_best=is_best, sacrifice=sacrifice,
                    missed_win=missed, is_book=book,
                    before_wp=before_wp, after_wp=after_wp,
                    best_gap_wp=best_gap_wp,
                    played_is_second=played_is_second,
                    second_gap_wp=second_gap_wp,
                )
                san = boards[index].san(move)
                review = {
                    "move_index": index,
                    "position_index": index + 1,
                    "move_number": boards[index].fullmove_number,
                    "player": mover_name,
                    "player_color": "white" if is_white else "black",
                    "san": san,
                    "uci": move.uci(),
                    "category": category,
                    "classification": classification_name(
                        category, self.lang),
                    "explanation": explanation_text(
                        category, self.lang, san=san,
                        best_move=best_move or "", wp_loss=wp_loss,
                        before_wp=before_wp, after_wp=after_wp,
                        sacrifice=sacrifice,
                    ),
                    "loss": int(loss),
                    "wp_loss": round(wp_loss, 2),
                    "before_wp": round(before_wp, 1),
                    "after_wp": round(after_wp, 1),
                    "scan_loss": move_metadata[index]["scan_loss"],
                    "best_move": best_move or "--",
                    "best_move_uci": best_uci,
                    "best_pv": list(best_before.get("pv", [])),
                    "is_best": is_best,
                    "sacrifice": sacrifice,
                    "critical": index in critical_moves,
                    "critical_reasons": list(move_metadata[index]["reasons"]),
                    "analysis_depth": best_before.get("depth"),
                    "before_score": before_player,
                    "after_score": after_player,
                    "before_mate": best_before.get("mate"),
                    "after_mate": after_best.get("mate"),
                }
                move_reviews.append(review)
                self.move_review_ready.emit(review)
                self.progress_changed.emit(
                    95 + int(5 * (index + 1) / max(1, total_moves))
                )

            summary = summarize_reviews(move_reviews)
            if self._cancelled():
                return
            self.progress_changed.emit(100)
            self.phase_changed.emit(("phase_done", {}))
            self.result_ready.emit({
                "evaluations": evaluations,
                "position_analyses": final_positions,
                "move_reviews": move_reviews,
                "white_move_reviews": [m for m in move_reviews if m["player_color"] == "white"],
                "black_move_reviews": [m for m in move_reviews if m["player_color"] == "black"],
                "counts": summary["counts"],
                "color_counts": summary["color_counts"],
                "total_moves": summary["total_moves"],
                "total_positions": total_positions,
                "estimated_quality": summary["estimated_quality"],
                "white_accuracy": summary["white_accuracy"],
                "black_accuracy": summary["black_accuracy"],
                "depth": self.depth,
                "deep_depth": self.deep_depth,
                "analysis_mode": self.profile_name,
                "analysis_mode_label": tr(self.profile["label_key"], self.lang),
                "critical_moves": sorted(critical_moves.keys()),
                "critical_positions": sorted_critical,
                "deep_positions": len(refined),
                "scan_positions": total_positions,
                "cache_stats": self.cache.stats(),
                "engine_threads": getattr(engine, "threads", None),
                "engine_hash": getattr(engine, "hash_size", None),
                "elapsed_seconds": round(time.monotonic() - started_at, 2),
            })

        except AnalysisCancelled:
            self.cancelled.emit()
        except Exception as error:
            if self.isInterruptionRequested():
                self.cancelled.emit()
            else:
                logger.exception("Full-game analysis failed")
                self.error_occurred.emit(str(error))
        finally:
            if self._owns_engine and self._engine is not None:
                self._engine.close()
                self._engine = None


class EvaluationChart(QWidget):
    position_clicked = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lang = "fa"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tr("chart_tooltip", self.lang))

    def set_language(self, lang):
        self.lang = lang
        self.setToolTip(tr("chart_tooltip", lang))
        self.update()

        self.evaluations = []
        self.current_index = None

        self.setMinimumHeight(105)
        self.setMaximumHeight(145)
        self.setMinimumWidth(220)

    def set_data(self, evaluations):
        self.evaluations = list(evaluations or [])
        self.update()

    def set_current_index(self, index):
        self.current_index = index
        self.update()

    def mousePressEvent(self, event):
        if len(self.evaluations) >= 2:
            left = 42
            right = self.width() - 14
            width = max(1, right - left)
            ratio = (event.position().x() - left) / width
            index = round(ratio * (len(self.evaluations) - 1))
            index = max(0, min(len(self.evaluations) - 1, index))
            self.position_clicked.emit(index)
        super().mousePressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#26241F"))

        if len(self.evaluations) < 2:
            painter.setPen(QColor("#9C978C"))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(
                14,
                35,
                tr("chart_empty", self.lang),
            )
            painter.end()
            return

        left = 42
        right = self.width() - 14
        top = 14
        bottom = self.height() - 34

        width = max(1, right - left)
        height = max(1, bottom - top)
        limit = max(200, min(1000, max(
            abs(v) for v in self.evaluations)))

        for value in (-1000, 0, 1000):
            y = bottom - (
                (value + limit) / (2 * limit)
            ) * height

            painter.setPen(QPen(QColor("#45423A"), 1))
            painter.drawLine(
                left,
                int(y),
                right,
                int(y),
            )

        points = []
        total = max(1, len(self.evaluations) - 1)

        for index, score in enumerate(self.evaluations):
            score = max(-limit, min(limit, score))
            x = left + (index / total) * width
            y = bottom - (
                (score + limit) / (2 * limit)
            ) * height
            points.append(QPointF(x, y))

        area = QPainterPath()
        area.moveTo(points[0].x(), bottom)
        area.lineTo(points[0])

        for point in points[1:]:
            area.lineTo(point)

        area.lineTo(points[-1].x(), bottom)
        area.closeSubpath()

        painter.fillPath(
            area,
            QColor(127, 196, 232, 40),
        )

        painter.setPen(
            QPen(
                QColor("#7FC4E8"),
                2.8,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
        )

        for index in range(len(points) - 1):
            painter.drawLine(
                points[index],
                points[index + 1],
            )

        end = points[-1]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#7FC4E8")))
        painter.drawEllipse(end, 4.5, 4.5)

        if (
            self.current_index is not None
            and 0 <= self.current_index < len(points)
        ):
            point = points[self.current_index]
            painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
            painter.setBrush(QBrush(QColor("#7FC4E8")))
            painter.drawEllipse(point, 4.0, 4.0)

        painter.setPen(QColor("#9C978C"))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(8, top + 4, "+{:.0f}".format(limit / 100))
        painter.drawText(
            12,
            int((top + bottom) / 2) + 4,
            "0",
        )
        painter.drawText(8, bottom, "-{:.0f}".format(limit / 100))
        painter.drawText(left, self.height() - 12, tr("chart_start", self.lang))
        end_text = tr("chart_end", self.lang)
        painter.drawText(
            right - painter.fontMetrics().horizontalAdvance(end_text),
            self.height() - 12,
            end_text,
        )

        painter.end()


class WinProbabilityBar(QWidget):
    """
    نوار تخمینی برتری سفید/سیاه بر اساس ارزیابی موتور.
    این مقدار WDL رسمی یا احتمال واقعی برد نیست.
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        self.score_cp = 0
        self.mate = None

        self.setMinimumWidth(26)
        self.setMaximumWidth(34)
        self.setMinimumHeight(250)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Expanding,
        )

    def set_evaluation(self, score_cp=None, mate=None):
        self.score_cp = (
            0 if score_cp is None else int(score_cp)
        )
        self.mate = mate
        self.update()

    def white_chance(self):
        if self.mate is not None:
            if self.mate > 0:
                return 99.0
            if self.mate < 0:
                return 1.0
            # mate == 0: sign lives in the score (see analysis_logic).
            if self.score_cp > 0:
                return 99.0
            if self.score_cp < 0:
                return 1.0

        return 50.0 + 49.0 * math.tanh(
            self.score_cp / 430.0
        )

    def paintEvent(self, event):
        # Mockup eval bar: slim rounded bar, dark (Black) on top, cream
        # (White) below, evaluation label inside the winning side.
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        white = self.white_chance()
        width, height = self.width(), self.height()
        white_h = int(height * white / 100.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#3A382F"))
        painter.drawRoundedRect(0, 0, width, height, 8, 8)
        if white_h > 0:
            painter.setBrush(QColor("#F0EAD8"))
            painter.save()
            painter.setClipRect(0, height - white_h, width, white_h)
            painter.drawRoundedRect(0, 0, width, height, 8, 8)
            painter.restore()
        if self.mate is not None:
            label = "M{}".format(abs(int(self.mate))) if self.mate else "M0"
        else:
            label = "{:.1f}".format(abs(self.score_cp) / 100.0)
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        if white >= 50:
            painter.setPen(QColor("#26241F"))
            painter.drawText(0, height - 22, width, 18,
                             Qt.AlignmentFlag.AlignCenter, label)
        else:
            painter.setPen(QColor("#ECE9E2"))
            painter.drawText(0, 4, width, 18,
                             Qt.AlignmentFlag.AlignCenter, label)
        painter.end()
