
import logging
import time
import math
from pathlib import Path

import chess

from PySide6.QtWidgets import (
    QWidget,
    QGridLayout,
    QPushButton,
    QSizePolicy,
)

from PySide6.QtCore import (
    Signal,
    Qt,
    QTimer,
    QPointF,
    QRectF,
)

logger = logging.getLogger(__name__)

# Move-quality badges use the classification PNG icons in image/
# (e.g. Blunder.png on the blundering piece), never emojis.

from PySide6.QtGui import (
    QPainter,
    QPen,
    QColor,
    QBrush,
    QFont,
    QPolygonF,
    QPixmap,
)


# ============================================================
# Image paths
# ============================================================

# chess_board.py is inside the ui folder.
# The image folder is located in the main project directory.

from app_paths import resource_dir

PROJECT_DIR = resource_dir()
IMAGE_DIR = PROJECT_DIR / "image"


# Piece symbols:
#
# White:
# wp.png  White Pawn
# wr.png  White Rook
# wn.png  White Knight
# wb.png  White Bishop
# wq.png  White Queen
# wk.png  White King
#
# Black:
# bp.png  Black Pawn
# br.png  Black Rook
# bn.png  Black Knight
# bb.png  Black Bishop
# bq.png  Black Queen
# bk.png  Black King


class SquareButton(QPushButton):
    """Single chessboard square with PNG piece images and coordinates."""

    def __init__(self, square, parent=None):
        super().__init__(parent)

        self.square = square

        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed
        )

        self.setMinimumSize(1, 1)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)

        self._base_color = QColor("#EBECD0")
        self._highlight_color = None

        # QPixmap instead of QSvgRenderer
        self._piece_renderer = None

        self._rank_text = ""
        self._file_text = ""

        self._coord_color = QColor("#739552")
        self._legal_move = False
        self._piece_symbol = ""

    def set_state(
        self,
        base_color,
        highlight_color,
        piece_renderer,
        rank_text="",
        file_text="",
        coord_color=None,
        legal_move=False,
        piece_symbol="",
    ):
        self._base_color = base_color
        self._highlight_color = highlight_color
        self._piece_renderer = piece_renderer

        self._rank_text = rank_text
        self._file_text = file_text

        if coord_color is not None:
            self._coord_color = coord_color

        self._legal_move = bool(legal_move)
        self._piece_symbol = piece_symbol or ""
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )

        rect = self.rect()

        # Square background
        painter.fillRect(rect, self._base_color)

        # Highlight
        if self._highlight_color is not None:
            painter.fillRect(
                rect,
                self._highlight_color
            )

        # Hover effect
        if self.underMouse():
            painter.fillRect(
                rect,
                QColor(255, 255, 255, 20)
            )

        # Legal move marker (Chess.com-style dot / capture ring)
        if self._legal_move:
            center = rect.center()
            radius = max(5.0, rect.width() * 0.13)
            painter.setPen(Qt.PenStyle.NoPen)
            if self._piece_renderer is None:
                painter.setBrush(QColor(20, 30, 20, 78))
                painter.drawEllipse(center, radius, radius)
            else:
                marker_pen = QPen(
                    QColor(20, 30, 20, 105),
                    max(3.0, rect.width() * 0.055)
                )
                painter.setPen(marker_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(
                    QRectF(rect).adjusted(
                        rect.width() * 0.08,
                        rect.height() * 0.08,
                        -rect.width() * 0.08,
                        -rect.height() * 0.08,
                    )
                )

        # ====================================================
        # Draw PNG chess piece
        # ====================================================

        if (
            self._piece_renderer is not None
            and not self._piece_renderer.isNull()
        ):
            margin = rect.width() * 0.055

            piece_rect = QRectF(rect).adjusted(
                margin,
                margin,
                -margin,
                -margin
            )

            painter.drawPixmap(
                piece_rect.toRect(),
                self._piece_renderer
            )

        elif self._piece_symbol:
            # Fallback if a piece PNG is missing: draw the Unicode glyph
            # instead of leaving the piece invisible.
            font = QFont("Segoe UI Symbol")
            font.setPixelSize(max(10, int(rect.width() * 0.72)))
            painter.setFont(font)
            painter.setPen(QColor("#111111"))
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter),
                             self._piece_symbol)

        # ====================================================
        # Coordinates
        # ====================================================

        if self._rank_text or self._file_text:

            font_size = max(
                8,
                int(round(rect.width() * 0.155))
            )

            font = QFont("Segoe UI")
            font.setPixelSize(font_size)
            font.setBold(True)

            painter.setFont(font)
            painter.setPen(self._coord_color)

            pad_x = max(
                3,
                int(rect.width() * 0.06)
            )

            pad_y = max(
                2,
                int(rect.height() * 0.045)
            )

            text_rect = QRectF(
                pad_x,
                pad_y,
                max(1.0, rect.width() - 2 * pad_x),
                max(1.0, rect.height() - 2 * pad_y)
            )

            if self._rank_text:
                painter.drawText(
                    text_rect,
                    int(
                        Qt.AlignmentFlag.AlignTop
                        | Qt.AlignmentFlag.AlignLeft
                    ),
                    self._rank_text
                )

            if self._file_text:
                painter.drawText(
                    text_rect,
                    int(
                        Qt.AlignmentFlag.AlignBottom
                        | Qt.AlignmentFlag.AlignRight
                    ),
                    self._file_text
                )

        painter.end()


# ============================================================
# Board overlay
# ============================================================

class BoardOverlay(QWidget):
    """
    Transparent layer for:
    - Move animation
    - Best move arrows
    - Move badges
    """

    def __init__(self, board_widget):
        super().__init__(board_widget)

        self.board_widget = board_widget

        self.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
            True
        )

        self.setAttribute(
            Qt.WidgetAttribute.WA_NoSystemBackground,
            True
        )

        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground,
            True
        )

        self.arrow_move = None

        self.badge_square = None
        self.badge_text = ""

        self.badge_color = QColor("#43C6A0")
        self.badge_icon_files = {
            "brilliant": "Brilliant.png", "great": "Great.png",
            "best": "Best.png", "excellent": "Excellent.png",
            "good": "Good.png", "book": "Book.png",
            "inaccuracy": "Inaccuracy.png",
            "mistake": "Mistake.png", "blunder": "Blunder.png",
            "miss": "Missed Win.png",
        }
        self.badge_icons = {}
        for category, filename in self.badge_icon_files.items():
            pixmap = QPixmap(str(IMAGE_DIR / filename))
            if not pixmap.isNull():
                self.badge_icons[category] = pixmap

        self.animation = None
        self.animation_started = 0.0
        self.animation_duration = 0.24

        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)

        self.show()
        self.raise_()

    def _tick(self):

        if self.animation is None:
            self.timer.stop()
            return

        if (
            time.monotonic() - self.animation_started
            >= self.animation_duration
        ):
            self.animation = None

            self.board_widget._animated_to_square = None

            self.board_widget.refresh()

            self.timer.stop()

        self.update()

    def animate_piece(
        self,
        from_square,
        to_square,
        piece_renderer
    ):

        if (
            piece_renderer is None
            or piece_renderer.isNull()
        ):
            return

        self.animation = (
            from_square,
            to_square,
            piece_renderer
        )

        self.animation_started = time.monotonic()

        self.board_widget._animated_to_square = to_square

        self.board_widget.refresh()

        self.timer.start()

        self.update()

    def set_guidance(
        self,
        best_move=None,
        badge_square=None,
        badge_text="",
        category="good"
    ):

        self.arrow_move = best_move

        self.badge_square = badge_square
        self.badge_text = badge_text

        colors = {
            "brilliant": "#1BACA6",
            "great": "#5C8BB0",
            "best": "#81B64C",
            "excellent": "#81B64C",
            "good": "#95B776",
            "book": "#A88865",
            "inaccuracy": "#F7C631",
            "mistake": "#E58F2A",
            "blunder": "#CA3431",
            "miss": "#FF7769",
            "missed_win": "#FF7769",
        }

        self.badge_color = QColor(
            colors.get(category, "#43C6A0")
        )

        self.update()

    def _center(self, square):

        button = self.board_widget.buttons.get(square)

        if button is None:
            return QPointF()

        return QPointF(
            button.geometry().center()
        )

    def paintEvent(self, event):

        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )

        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform
        )

        # ====================================================
        # Best move arrow
        # ====================================================

        if self.arrow_move is not None:

            start = self._center(
                self.arrow_move.from_square
            )

            end = self._center(
                self.arrow_move.to_square
            )

            pen = QPen(
                QColor(77, 201, 255, 220),
                max(
                    4,
                    self.board_widget._square_size * 0.075
                )
            )

            pen.setCapStyle(
                Qt.PenCapStyle.RoundCap
            )

            painter.setPen(pen)

            painter.drawLine(start, end)

            painter.setBrush(
                QColor(77, 201, 255, 235)
            )

            painter.setPen(
                Qt.PenStyle.NoPen
            )

            angle = math.atan2(
                end.y() - start.y(),
                end.x() - start.x()
            )

            size = max(
                11,
                self.board_widget._square_size * 0.19
            )

            p1 = QPointF(
                end.x() - size * math.cos(angle - 0.48),
                end.y() - size * math.sin(angle - 0.48)
            )

            p2 = QPointF(
                end.x() - size * math.cos(angle + 0.48),
                end.y() - size * math.sin(angle + 0.48)
            )

            painter.drawPolygon(
                QPolygonF([end, p1, p2])
            )

        # ====================================================
        # Move badge
        # ====================================================

        if (
            self.badge_square is not None
            and self.badge_text
        ):

            center = self._center(
                self.badge_square
            )

            radius = max(
                11,
                self.board_widget._square_size * 0.18
            )

            category = str(self.badge_text).lower()
            if category == "missed_win":
                category = "miss"
            icon = self.badge_icons.get(category)
            # Badge sits at the top-right corner of the destination square.
            square_size = self.board_widget._square_size
            badge_center = QPointF(
                center.x() + square_size * 0.34,
                center.y() - square_size * 0.34,
            )
            icon_size = max(22, int(square_size * 0.42))

            if icon is not None and not icon.isNull():
                # The PNG already contains its coloured circle, so draw it
                # as-is on the moved piece (no extra circle behind it).
                scaled = icon.scaled(
                    icon_size, icon_size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                painter.drawPixmap(
                    int(badge_center.x() - scaled.width() / 2),
                    int(badge_center.y() - scaled.height() / 2),
                    scaled
                )
            else:
                # Fallback only if an icon file is missing.
                painter.setPen(QPen(QColor("#FFFFFF"), 2))
                painter.setBrush(QBrush(self.badge_color))
                painter.drawEllipse(badge_center, icon_size / 2, icon_size / 2)
                painter.setPen(QColor("#FFFFFF"))
                font = QFont("Segoe UI")
                font.setPixelSize(max(8, int(square_size * 0.14)))
                font.setBold(True)
                painter.setFont(font)
                painter.drawText(
                    QRectF(badge_center.x() - radius, badge_center.y() - radius,
                           radius * 2, radius * 2),
                    int(Qt.AlignmentFlag.AlignCenter),
                    category[:3].upper(),
                )


        # ====================================================
        # Piece animation using PNG
        # ====================================================

        if self.animation is not None:

            from_sq, to_sq, piece_renderer = self.animation

            elapsed = min(
                1.0,
                (
                    time.monotonic()
                    - self.animation_started
                ) / self.animation_duration
            )

            # Smooth movement
            progress = (
                elapsed * elapsed * (3 - 2 * elapsed)
            )

            start = self._center(from_sq)
            end = self._center(to_sq)

            x = (
                start.x()
                + (end.x() - start.x()) * progress
            )

            y = (
                start.y()
                + (end.y() - start.y()) * progress
            )

            size = max(
                24.0,
                self.board_widget._square_size * 0.89
            )

            target = QRectF(
                x - size / 2,
                y - size / 2,
                size,
                size
            )

            if (
                piece_renderer is not None
                and not piece_renderer.isNull()
            ):

                painter.drawPixmap(
                    target.toRect(),
                    piece_renderer
                )

        painter.end()


# ============================================================
# Chess board widget
# ============================================================

class ChessBoard(QWidget):

    square_clicked = Signal(chess.Square)

    # Chess.com-style board colors
    LIGHT = "#EBECD0"
    DARK = "#739552"

    LAST_MOVE = "#F6F669"
    SELECTED = "#BBCB44"

    # Coordinate colors
    COORD_LIGHT = "#739552"
    COORD_DARK = "#EBECD0"

    def __init__(self, parent=None):

        super().__init__(parent)

        self.setLayoutDirection(
            Qt.LayoutDirection.LeftToRight
        )

        self.board = chess.Board()

        self.selected_square = None
        self.last_move = None
        self.legal_squares = set()

        self.flipped = False

        self.buttons = {}

        # PNG cache
        self._renderers = {}

        self._square_size = 0

        self._animated_to_square = None

        self.setMinimumSize(320, 320)

        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding
        )

        self.grid = QGridLayout(self)

        self.grid.setSpacing(0)

        self.grid.setContentsMargins(
            0, 0, 0, 0
        )

        self.grid.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.create_board()

        self.overlay = BoardOverlay(self)

        self.refresh()

    # ========================================================
    # Square size
    # ========================================================

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return width

    # ========================================================
    # Load PNG piece
    # ========================================================

    def _get_piece_renderer(self, piece):

        if piece is None:
            return None

        symbol = piece.symbol()

        # Use cached image if available
        if symbol in self._renderers:
            return self._renderers[symbol]

        # python-chess:
        # White pieces have uppercase symbols.
        # Black pieces have lowercase symbols.

        color_prefix = (
            "w" if piece.color == chess.WHITE else "b"
        )

        piece_name = symbol.lower()

        filename = (
            color_prefix + piece_name + ".png"
        )

        image_path = IMAGE_DIR / filename

        pixmap = QPixmap(str(image_path))

        if pixmap.isNull():

            logger.warning("Could not load piece image: %s", image_path)

            self._renderers[symbol] = None

            return None

        self._renderers[symbol] = pixmap

        return pixmap

    # ========================================================
    # Create board
    # ========================================================

    def create_board(self):

        for square in chess.SQUARES:

            button = SquareButton(
                square,
                self
            )

            button.clicked.connect(
                lambda checked=False, s=square:
                self.square_clicked.emit(s)
            )

            self.buttons[square] = button

        self._reposition_squares()

    # ========================================================
    # Flip board
    # ========================================================

    def set_flipped(self, flipped):

        self.flipped = bool(flipped)

        self._reposition_squares()

        self.refresh()

        self.overlay.raise_()

    # ========================================================
    # Reposition squares
    # ========================================================

    def _reposition_squares(self):

        for square, button in self.buttons.items():

            rank = chess.square_rank(square)
            file = chess.square_file(square)

            if self.flipped:

                row = rank
                col = 7 - file

            else:

                row = 7 - rank
                col = file

            self.grid.removeWidget(button)

            self.grid.addWidget(
                button,
                row,
                col
            )

    # ========================================================
    # Resize event
    # ========================================================

    def resizeEvent(self, event):

        super().resizeEvent(event)

        square_size = max(
            1,
            min(self.width(), self.height()) // 8
        )

        if square_size != self._square_size:

            self._square_size = square_size

            for button in self.buttons.values():

                button.setFixedSize(
                    square_size,
                    square_size
                )

            self.refresh()

        if hasattr(self, "overlay"):

            self.overlay.setGeometry(
                self.rect()
            )

            self.overlay.raise_()

    # ========================================================
    # Set chess position
    # ========================================================

    def set_position(
        self,
        board,
        last_move=None,
        animate=True
    ):

        old_board = self.board.copy()

        self.board = board.copy()

        self.last_move = last_move

        self.selected_square = None
        self.legal_squares.clear()

        self.refresh()

        if not animate and hasattr(self, "overlay"):
            self.overlay.animation = None
            self.overlay.timer.stop()
            self._animated_to_square = None
            self.refresh()

        if animate and last_move is not None:

            piece = None

            if old_board.piece_at(
                last_move.from_square
            ):

                piece = old_board.piece_at(
                    last_move.from_square
                )

                anim_from = last_move.from_square
                anim_to = last_move.to_square

            elif (
                old_board.piece_at(last_move.to_square)
                and self.board.piece_at(last_move.from_square)
            ):

                # Castling rook animation
                piece = old_board.piece_at(
                    last_move.to_square
                )

                anim_from = last_move.to_square
                anim_to = last_move.from_square

            else:

                piece = None

            if piece is not None:

                renderer = self._get_piece_renderer(
                    piece
                )

                self.overlay.animate_piece(
                    anim_from,
                    anim_to,
                    renderer
                )

        self.overlay.raise_()

    # ========================================================
    # Best move guidance
    # ========================================================

    def set_guidance(
        self,
        best_move_uci=None,
        badge_square=None,
        badge_text="",
        category="good"
    ):

        move = None

        if best_move_uci:

            try:

                candidate = chess.Move.from_uci(
                    best_move_uci
                )

                if candidate in self.board.legal_moves:
                    move = candidate

            except (ValueError, TypeError):
                pass

        self.overlay.set_guidance(
            move,
            badge_square,
            badge_text,
            category
        )

        self.overlay.raise_()

    # ========================================================
    # Select square
    # ========================================================

    def select_square(self, square):

        self.selected_square = square

        self.refresh()

    def set_legal_moves(self, moves):
        """Highlight legal destination squares for the selected piece."""
        self.legal_squares = set(moves or [])
        self.refresh()

    def clear_selection(self):
        self.selected_square = None
        self.legal_squares.clear()
        self.refresh()

    # ========================================================
    # Refresh board
    # ========================================================

    def refresh(self):

        for square, button in self.buttons.items():

            rank = chess.square_rank(square)
            file = chess.square_file(square)

            is_light = (
                (file + rank) % 2 == 1
            )

            base_color = QColor(
                self.LIGHT if is_light else self.DARK
            )

            coord_color = QColor(
                self.COORD_LIGHT
                if is_light
                else self.COORD_DARK
            )

            highlight = None

            # Last move highlight
            if (
                self.last_move is not None
                and square in (
                    self.last_move.from_square,
                    self.last_move.to_square
                )
            ):

                highlight = QColor(
                    self.LAST_MOVE
                )

            # Selected square highlight
            if square == self.selected_square:

                highlight = QColor(
                    self.SELECTED
                )

            # King in check highlight
            piece_on_square = self.board.piece_at(square)
            if (
                piece_on_square is not None
                and piece_on_square.piece_type == chess.KING
                and piece_on_square.color == self.board.turn
                and self.board.is_check()
            ):
                highlight = QColor(220, 60, 50, 170)

            # Get piece
            piece = self.board.piece_at(square)

            if (
                square == self._animated_to_square
                or piece is None
            ):

                renderer = None

            else:

                renderer = self._get_piece_renderer(
                    piece
                )

            # Fallback glyph only if the piece PNG failed to load.
            # Never on the animation destination square: the travelling
            # piece is drawn by the overlay, and a letter/glyph there
            # would flash in the square before the piece arrives.
            piece_symbol = ""
            if (
                piece is not None
                and renderer is None
                and square != self._animated_to_square
            ):
                glyphs = (
                    "♙♘♗♖♕♔" if piece.color == chess.WHITE
                    else "♟♞♝♜♛♚"
                )
                piece_symbol = glyphs[piece.piece_type - 1]

            # Visual position
            v_row = (
                rank if self.flipped
                else 7 - rank
            )

            v_col = (
                7 - file if self.flipped
                else file
            )

            # Coordinates
            rank_text = (
                str(rank + 1)
                if v_col == 0
                else ""
            )

            file_text = (
                chess.FILE_NAMES[file]
                if v_row == 7
                else ""
            )

            button.set_state(
                base_color=base_color,
                highlight_color=highlight,
                piece_renderer=renderer,
                rank_text=rank_text,
                file_text=file_text,
                coord_color=coord_color,
                legal_move=(square in self.legal_squares),
                piece_symbol=piece_symbol,
            )

        if hasattr(self, "overlay"):

            self.overlay.setGeometry(
                self.rect()
            )

            self.overlay.raise_()
