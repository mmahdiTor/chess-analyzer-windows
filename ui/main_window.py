
import logging
import sys
import re
import chess
import chess.pgn

from pathlib import Path

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QSizePolicy,
    QWidget,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QFrame,
    QStackedWidget,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QFileDialog,
    QMessageBox,
    QComboBox,
    QProgressBar,
    QHeaderView,
    QGridLayout,
    QListWidget,
    QListWidgetItem,
    QAbstractItemView,
    QInputDialog,
    QScrollArea,
)

from PySide6.QtCore import Qt, QThread, Signal, QTimer, QSettings, QUrl
from PySide6.QtGui import QColor, QIcon, QPixmap, QDesktopServices

from app_paths import resource_dir, writable_dir
from chesscom_downloader import (
    get_archives,
    download_month,
)

from engine.engine_service import AnalysisCancelled, EngineService, SharedEngine
from ui.analysis_logic import (
    CATEGORIES,
    DiskPositionCache,
    PositionCache,
    normalize_category,
)
from ui.chess_board import ChessBoard
from ui import app_config
from ui.i18n import (
    classification_banner,
    classification_name,
    explanation_text,
    is_rtl,
    localize_number,
    normalize_language,
    tr,
)
from ui.game_analyzer import (
    FullGameAnalysisWorker,
    EvaluationChart,
    WinProbabilityBar,
)


logger = logging.getLogger(__name__)

# Move-quality PNG icons, used on the board badge, in the move lists and
# in the report.  Great has its own blue Great.png, distinct from Excellent.
IMAGE_DIR = resource_dir() / "image"
# Official logo: two-tone geometric knight chosen by Mahdi
# (concept 3).  logo.ico is the multi-size Windows icon.
LOGO_PNG = IMAGE_DIR / "logo.png"
LOGO_ICO = IMAGE_DIR / "logo.ico"


def app_icon():
    """Window/taskbar icon; .ico on Windows, PNG fallback elsewhere."""
    for path in (LOGO_ICO, LOGO_PNG):
        if path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
    return QIcon()


def logo_pixmap(size):
    pixmap = QPixmap(str(LOGO_PNG))
    if pixmap.isNull():
        pixmap = QPixmap(str(IMAGE_DIR / "wn.png"))
    if not pixmap.isNull():
        pixmap = pixmap.scaled(
            int(size), int(size), Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
    return pixmap


QUALITY_ICON_FILES = {
    "brilliant": "Brilliant.png",
    "great": "Great.png",
    "best": "Best.png",
    "excellent": "Excellent.png",
    "good": "Good.png",
    "book": "Book.png",
    "inaccuracy": "Inaccuracy.png",
    "mistake": "Mistake.png",
    "blunder": "Blunder.png",
    "miss": "Missed Win.png",
}

# Chess.com-like classification colours, used consistently in the report,
# the move lists and the board badge.
QUALITY_COLORS = {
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
}
_QUALITY_PIXMAP_CACHE = {}

def quality_pixmap(category, size):
    key = (normalize_category(category), int(size))
    if key not in _QUALITY_PIXMAP_CACHE:
        filename = QUALITY_ICON_FILES.get(key[0])
        pixmap = QPixmap(str(IMAGE_DIR / filename)) if filename else QPixmap()
        if not pixmap.isNull():
            pixmap = pixmap.scaled(
                key[1], key[1], Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        _QUALITY_PIXMAP_CACHE[key] = pixmap
    return _QUALITY_PIXMAP_CACHE[key]


# ==================================================
# Download Worker
# ==================================================

class DownloadWorker(QThread):

    result_ready = Signal(object)
    error_occurred = Signal(str)

    def __init__(self, mode, username, archive_url=None, lang="fa"):
        super().__init__()

        self.mode = mode
        self.username = username
        self.archive_url = archive_url
        self.lang = lang

    def cancel(self):
        self.requestInterruption()

    def run(self):
        try:

            if self.mode == "archives":
                result = get_archives(self.username, self.lang)

            elif self.mode == "download":
                result = download_month(
                    self.username,
                    self.archive_url,
                    self.lang,
                )

            else:
                raise ValueError(tr("invalid_operation", self.lang))

            self.result_ready.emit({
                "mode": self.mode,
                "data": result,
            })

        except Exception as error:
            logger.exception("Download worker failed (mode=%s)", self.mode)
            self.error_occurred.emit(str(error))


# ==================================================
# Stockfish Analysis Worker
# ==================================================

class AnalysisWorker(QThread):
    """Single-position analysis with its own user-chosen depth.

    This is separate from full-game analysis, whose depth policy is locked
    at 15 -> 21 in ui/analysis_logic.py.
    """

    result_ready = Signal(object)
    error_occurred = Signal(str)
    cancelled = Signal()

    def __init__(self, board, depth=15, multipv=3, shared_engine=None):
        super().__init__()
        self.board = board.copy()
        self.depth = depth
        self.multipv = multipv
        self.shared_engine = shared_engine or SharedEngine()

    def cancel(self):
        self.requestInterruption()
        self.shared_engine.request_stop()

    def run(self):
        try:
            engine_service = self.shared_engine.get()
            results = engine_service.analyze(
                self.board,
                depth=self.depth,
                multipv=self.multipv,
            )
            if self.isInterruptionRequested():
                self.cancelled.emit()
                return
            self.result_ready.emit(results)
        except AnalysisCancelled:
            self.cancelled.emit()
        except Exception as error:
            if self.isInterruptionRequested():
                self.cancelled.emit()
            else:
                logger.exception("Single-position analysis failed")
                self.error_occurred.emit(str(error))


class PgnLoadWorker(QThread):
    """Parse a (possibly large) PGN file off the GUI thread."""

    result_ready = Signal(object)
    error_occurred = Signal(str)

    def __init__(self, file_path, lang="fa"):
        super().__init__()
        self.file_path = Path(file_path)
        self.lang = lang

    def cancel(self):
        self.requestInterruption()

    def run(self):
        try:
            if not self.file_path.exists():
                raise FileNotFoundError(tr("file_not_found", self.lang, path=self.file_path))
            games = []
            skipped = 0
            with open(self.file_path, "r", encoding="utf-8-sig") as handle:
                while True:
                    if self.isInterruptionRequested():
                        return
                    game = chess.pgn.read_game(handle)
                    if game is None:
                        break
                    if game.errors:
                        skipped += 1
                        continue
                    games.append(game)
            if not games:
                raise ValueError(tr("no_valid_game_pgn", self.lang))
            self.result_ready.emit(
                {"games": games, "skipped": skipped, "path": self.file_path}
            )
        except Exception as error:
            logger.exception("Loading PGN failed: %s", self.file_path)
            self.error_occurred.emit(str(error))


class SquareBoardArea(QWidget):
    """Keeps the chess board perfectly square and centered.

    Geometry depends only on the container size, never on move content,
    so navigating moves cannot shift the layout.
    """

    def __init__(self, board):
        super().__init__()
        self.board = board
        self.board.setParent(self)
        self.board.setMinimumSize(0, 0)
        self.board.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumSize(0, 0)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self.contentsRect()
        side = min(rect.width(), rect.height())
        if side <= 0:
            return
        self.board.setGeometry(
            (rect.width() - side) // 2, (rect.height() - side) // 2,
            side, side)


# ==================================================
# Main Window
# ==================================================

class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("Chess Analyzer")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1024, 640)

        # Language: Persian (RTL) by default, persisted across sessions.
        self.settings = QSettings("ChessAnalyzer", "ChessAnalyzer")
        self.lang = normalize_language(
            self.settings.value("language", "fa")
        )
        EngineService.lang = self.lang
        self._i18n_bindings = []  # (widget, setter_name, key, kwargs)
        self.connected_username = ""
        self._summary_result = None
        self._summary_counts = {}
        self._report_state = "waiting"  # waiting|analyzing|ready|cancelled|failed
        self._phase_state = None  # (key, kwargs) of last analysis phase
        self._key_moment_review = None
        self.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if is_rtl(self.lang)
            else Qt.LayoutDirection.LeftToRight
        )
        self.full_analysis_worker = None

        self.worker = None
        self.analysis_worker = None
        self.pgn_load_worker = None
        # One Stockfish process and one position cache for the whole app.
        # The cache persists on disk across sessions (namespaced by the
        # Stockfish binary, so an engine upgrade invalidates it), which
        # makes re-analysing a game and common opening positions fast
        # without changing any evaluation.  Disk problems degrade to
        # memory-only caching inside DiskPositionCache.
        self.shared_engine = SharedEngine()
        try:
            self.position_cache = DiskPositionCache(
                namespace=EngineService.cache_namespace()
            )
        except Exception:
            logger.exception("Disk position cache unavailable; using memory")
            self.position_cache = PositionCache()
        self.cancel_analysis_buttons = []
        self._closing = False
        self._close_retry_scheduled = False
        self._full_analysis_phase = ""

        self.archives = []
        self.loaded_games = []

        self.current_game = None
        self.current_board = chess.Board()
        self.current_position = 0
        self.current_moves = []
        self.is_variation_mode = False
        self.variation_moves = []
        self.analysis_results = []
        self.selected_variation_index = 0
        self.analysis_request_fen = None
        self.pending_position_analysis = False
        self.position_analysis_results = []
        self.move_reviews = []
        self.selected_analysis_depth = 12
        self.board_flipped = False
        self.flip_labels = []
        self.flip_circle_buttons = []
        self.player_widgets = {
            "overview": {},
            "review": {},
        }

        self.player_card_layouts = {}

        self.setup_style()
        self.create_interface()

    # ==================================================
    # Style
    # ==================================================

    
    # ==================================================
    # Style
    # ==================================================

    # ==================================================
    # Language (Persian / English, live switching)
    # ==================================================

    def t(self, key, **kwargs):
        return tr(key, self.lang, **kwargs)

    def num(self, value):
        return localize_number(value, self.lang)

    def bind_text(self, widget, key, **kwargs):
        """Set widget text now and re-set it on every language switch."""
        self._i18n_bindings.append((widget, "setText", key, kwargs))
        widget.setText(self.t(key, **kwargs))
        return widget

    def bind_placeholder(self, widget, key, **kwargs):
        self._i18n_bindings.append(
            (widget, "setPlaceholderText", key, kwargs))
        widget.setPlaceholderText(self.t(key, **kwargs))
        return widget

    def bind_tooltip(self, widget, key, **kwargs):
        self._i18n_bindings.append((widget, "setToolTip", key, kwargs))
        widget.setToolTip(self.t(key, **kwargs))
        return widget

    def set_language(self, language, persist=True):
        language = normalize_language(language)
        changed = language != self.lang
        self.lang = language
        EngineService.lang = language
        if persist:
            self.settings.setValue("language", language)
            self.settings.sync()
        direction = (Qt.LayoutDirection.RightToLeft if is_rtl(language)
                     else Qt.LayoutDirection.LeftToRight)
        app = QApplication.instance()
        if app is not None:
            app.setLayoutDirection(direction)
        self.setLayoutDirection(direction)
        from ui.i18n import TRANSLATIONS
        for widget, setter, key, kwargs in self._i18n_bindings:
            text = (self.t(key, **kwargs) if key in TRANSLATIONS else key)
            getattr(widget, setter)(text)
        for button, code in getattr(self, "language_buttons", {}).items():
            button.setChecked(code == language)
        self._refresh_dynamic_texts()
        return changed

    def _refresh_dynamic_texts(self):
        """Re-render state-dependent labels in the current language."""
        if not hasattr(self, "pages"):
            return
        direction = (Qt.LayoutDirection.RightToLeft if is_rtl(self.lang)
                     else Qt.LayoutDirection.LeftToRight)
        # Board/panel order stays [board, panel] left-to-right in both
        # languages (approved mockups); text panels follow the language.
        for widget in (getattr(self, "info_panel", None),
                       getattr(self, "report_panel", None),
                       getattr(self, "move_table", None),
                       getattr(self, "overview_move_table", None),
                       getattr(self, "games_table", None),
                       getattr(self, "recent_table", None),
                       getattr(self, "history_table", None)):
            if widget is not None:
                widget.setLayoutDirection(direction)
        text_alignment = (
            Qt.AlignmentFlag.AlignRight if is_rtl(self.lang)
            else Qt.AlignmentFlag.AlignLeft)
        for view in ("overview", "review"):
            for widgets in self.player_widgets.get(view, {}).values():
                widgets["card"].setLayoutDirection(direction)
                widgets["name"].setAlignment(
                    text_alignment | Qt.AlignmentFlag.AlignVCenter)
                widgets["meta"].setAlignment(
                    text_alignment | Qt.AlignmentFlag.AlignVCenter)
        for label in (getattr(self, "dashboard_player_name", None),
                      getattr(self, "dashboard_player_meta", None),
                      getattr(self, "dashboard_player_games", None)):
            if label is not None:
                label.setAlignment(
                    text_alignment | Qt.AlignmentFlag.AlignVCenter)
        for chart in (getattr(self, "analysis_chart", None),
                      getattr(self, "review_chart", None)):
            if chart is not None:
                chart.set_language(self.lang)
        if hasattr(self, "win_probability_bar"):
            self.win_probability_bar.setToolTip(self.t("eval_bar_tooltip"))
        if hasattr(self, "overview_eval_bar"):
            self.overview_eval_bar.setToolTip(self.t("eval_bar_tooltip"))
        self._refresh_table_headers()
        self._refresh_depth_combo()
        self._refresh_flip_buttons()
        self._refresh_dashboard_player()
        self._fill_recent_tables()
        self._refresh_cache_stats()
        self.update_player_cards()
        self._refresh_report_texts()
        self.update_summary_cards(self._summary_counts, self._summary_result)
        self.populate_move_table()
        if self.current_game is not None:
            self._refresh_game_info()
            self._refresh_position_labels()
            if not self.is_variation_mode:
                self.show_cached_position_analysis(self.current_position)
            else:
                self._show_variation_state(
                    restart_analysis=False)
        else:
            self._reset_review_info()
        if hasattr(self, "status_label") and not (
                self.worker is not None and self.worker.isRunning()):
            self.status_label.setText(self.t("ready_download"))
        if hasattr(self, "archive_combo") and not self.archives:
            if self.archive_combo.count():
                self.archive_combo.setItemText(
                    0, self.t("fetch_archives_first"))

    def _refresh_table_headers(self):
        if hasattr(self, "games_table"):
            self.games_table.setHorizontalHeaderLabels([
                self.t("col_white"), self.t("col_black"),
                self.t("col_result"), self.t("col_date")])
        for table in (getattr(self, "recent_table", None),
                      getattr(self, "history_table", None)):
            if table is not None:
                table.setHorizontalHeaderLabels([
                    self.t("col_opponent"), self.t("col_game_type"),
                    self.t("col_result"), self.t("col_your_accuracy"),
                    self.t("col_date")])
        for table in (getattr(self, "move_table", None),
                      getattr(self, "overview_move_table", None)):
            if table is not None:
                table.setHorizontalHeaderLabels([
                    self.t("col_number"), self.t("col_white_short"),
                    self.t("col_black_short")])

    def _refresh_depth_combo(self):
        if not hasattr(self, "depth_combo"):
            return
        specs = [(10, "depth_fast"), (15, "depth_balanced"),
                 (20, "depth_precise"), (25, "depth_deep"),
                 (30, "depth_very_deep")]
        current = self.depth_combo.currentData()
        self.depth_combo.blockSignals(True)
        self.depth_combo.clear()
        for depth, key in specs:
            self.depth_combo.addItem(
                self.t(key, depth=self.num(depth)), depth)
        index = self.depth_combo.findData(current if current else 15)
        self.depth_combo.setCurrentIndex(max(0, index))
        self.depth_combo.blockSignals(False)

    def _refresh_flip_buttons(self):
        # Dynamic label: name the side you will switch TO.
        text = self.t("flip_to_white" if self.board_flipped
                      else "flip_to_black")
        for label in getattr(self, "flip_labels", []):
            label.setText(text)
        for button in getattr(self, "flip_circle_buttons", []):
            button.setToolTip(text)

    def _make_flip_control(self):
        """Circular flip button + dynamic label (approved v5 design).

        Lives centered in the top player-card row above the board;
        dark gray (not green), white circular-arrow icon.
        """
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        container.setFixedHeight(42)
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        button = QPushButton("⟳")
        button.setObjectName("flipCircle")
        button.setFixedSize(40, 40)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(self.toggle_board_orientation)
        label = QLabel()
        label.setObjectName("flipLabel")
        label.setFixedWidth(118)
        label.setAlignment(Qt.AlignmentFlag.AlignVCenter |
                           Qt.AlignmentFlag.AlignCenter)
        row.addWidget(button)
        row.addWidget(label)
        self.flip_circle_buttons.append(button)
        self.flip_labels.append(label)
        self._refresh_flip_buttons()
        return container

    def setup_style(self):
        # Approved v2 mockup palette (draw_mockups.py):
        # BG #1B1A17, sidebar #23211D, card #26241F, border #33312A,
        # green #81B64C, text #ECE9E2, muted #9C978C.
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #1B1A17;
                color: #ECE9E2;
                font-family: "Segoe UI", "Tahoma", "Noto Sans Arabic", sans-serif;
                font-size: 14px;
            }
            QWidget#centralWidget { background-color: #1B1A17; }
            QLabel { background: transparent; border: none; }
            QLabel#muted { color: #9C978C; font-size: 13px; }
            QLabel#sectionTitle {
                color: #ECE9E2; font-size: 17px; font-weight: 700;
            }
            QLabel#heroTitle {
                color: #ECE9E2; font-size: 25px; font-weight: 700;
            }
            QLabel#greeting {
                color: #ECE9E2; font-size: 29px; font-weight: 700;
            }
            QFrame#sidebar {
                background-color: #23211D;
                border: none;
            }
            QFrame#panel, QFrame#statCard, QFrame#reportHero,
            QFrame#playerCard {
                background-color: #26241F;
                border: 1px solid #33312A;
                border-radius: 16px;
            }
            QFrame#statCard { border-radius: 14px; }
            QFrame#playerCard { border-radius: 14px; }
            QFrame#playerCard[active="true"] { border: 1px solid #81B64C; }
            QLabel#playerAvatar {
                background-color: #45423A; color: #FFFFFF;
                border-radius: 11px; font-size: 19px; font-weight: 700;
            }
            QLabel#playerAvatar[winner="true"] { background-color: #81B64C; }
            QLabel#playerName {
                color: #ECE9E2; font-size: 16px; font-weight: 700;
            }
            QLabel#playerMeta { color: #9C978C; font-size: 12px; }
            QLabel#playerResult {
                color: #C9C4B8; font-size: 12px; font-weight: 700;
                padding: 6px 12px; background-color: #33312A;
                border-radius: 9px;
            }
            QLabel#playerResult[outcome="win"] {
                color: #A5D66D; background-color: #2E4420;
            }
            QLabel#playerResult[outcome="loss"] {
                color: #E88A7D; background-color: #472622;
            }
            QLabel#statValue {
                color: #ECE9E2; font-size: 20px; font-weight: 700;
            }
            QLabel#accuracyValue {
                color: #A5D66D; font-size: 37px; font-weight: 700;
            }
            QLabel#accuracyValueBlack {
                color: #E8B45C; font-size: 37px; font-weight: 700;
            }
            QLabel#statTitle {
                color: #9C978C; font-size: 12px; font-weight: 600;
            }
            QLabel#qualityBadge {
                background-color: #3A4A2E; color: #FFFFFF;
                border-radius: 12px; padding: 8px 12px;
                font-size: 18px; font-weight: 700;
            }
            QLabel#infoLabel { color: #C9C4B8; font-size: 15px; }
            QLabel#infoValue {
                color: #ECE9E2; font-size: 16px; font-weight: 700;
            }
            QLabel#infoValueGreen {
                color: #A5D66D; font-size: 16px; font-weight: 700;
            }
            QLabel#branchValue { color: #C9C4B8; font-size: 13px; }
            QFrame#infoCard {
                background-color: #26241F; border: 1px solid #33312A;
                border-radius: 16px;
            }
            QFrame#divider { background-color: #33312A; border: none; }
            QPushButton {
                background-color: #3A382F; color: #ECE9E2;
                border: 1px solid #3A382F; border-radius: 11px;
                padding: 9px 13px; font-weight: 600;
            }
            QPushButton:hover { background-color: #45423A; }
            QPushButton:pressed { background-color: #26241F; }
            QPushButton:disabled {
                background-color: #26241F; color: #6E6A5E;
                border-color: #33312A;
            }
            QPushButton#primary {
                background-color: #81B64C; color: #FFFFFF;
                border: 1px solid #81B64C; border-bottom: 4px solid #5D8A34;
                font-size: 16px; font-weight: 700; border-radius: 13px;
            }
            QPushButton#primary:hover { background-color: #95C65A; }
            QPushButton#primary:disabled {
                background-color: #3A4A2E; color: #9C978C;
                border-color: #3A4A2E;
            }
            QPushButton#quiet {
                background-color: #26241F; border: 1px solid #33312A;
                font-size: 13px; padding: 7px 10px;
            }
            QPushButton#flipCircle {
                background-color: #33312A; color: #FFFFFF;
                border: 1px solid #4A473E; border-radius: 20px;
                font-size: 21px; padding: 0px;
            }
            QPushButton#flipCircle:hover {
                background-color: #403E35; border-color: #5A564A;
            }
            QLabel#flipLabel {
                color: #ECE9E2; font-size: 13px; font-weight: 600;
            }
            QPushButton#navButton {
                background-color: transparent; color: #C9C4B8;
                border: none; border-radius: 12px;
                text-align: left; padding: 10px 14px; font-size: 16px;
            }
            QPushButton#navButton:hover { background-color: #2E2C26; }
            QPushButton#navButton:checked {
                background-color: #81B64C; color: #FFFFFF; font-weight: 700;
            }
            QPushButton#langButton {
                background-color: transparent; color: #9C978C;
                border: none; border-radius: 9px;
                padding: 8px 4px; font-size: 14px;
            }
            QPushButton#langButton:checked {
                background-color: #3A382F; color: #ECE9E2; font-weight: 700;
            }
            QPushButton#navMove {
                background-color: #3A382F; color: #FFFFFF;
                border: none; border-radius: 12px;
                font-size: 19px; padding: 6px;
            }
            QPushButton#navMove:hover { background-color: #45423A; }
            QPushButton#navMoveNext {
                background-color: #81B64C; color: #FFFFFF;
                border: none; border-radius: 12px;
                font-size: 19px; padding: 6px;
            }
            QPushButton#navMoveNext:hover { background-color: #95C65A; }
            QPushButton#navMove:disabled, QPushButton#navMoveNext:disabled {
                background-color: #26241F; color: #6E6A5E;
            }
            QFrame#langSwitch {
                background-color: #171612; border: none; border-radius: 12px;
            }
            QLineEdit, QComboBox {
                background-color: #171612; color: #ECE9E2;
                border: 1px solid #3A382F; border-radius: 12px;
                padding: 10px 12px; selection-background-color: #5C8A3C;
            }
            QLineEdit:focus, QComboBox:focus { border: 1px solid #81B64C; }
            QComboBox QAbstractItemView {
                background-color: #26241F; color: #ECE9E2;
                selection-background-color: #3D5228; border: 1px solid #33312A;
            }
            QTableWidget, QListWidget {
                background-color: transparent; color: #ECE9E2;
                border: none; gridline-color: #33312A;
                selection-background-color: #3D5228;
                selection-color: #FFFFFF; outline: none;
            }
            QTableWidget::item, QListWidget::item {
                padding: 6px; border: none;
                border-bottom: 1px solid #33312A;
            }
            QTableWidget::item:selected, QListWidget::item:selected {
                background-color: #3D5228; color: #FFFFFF;
                border-radius: 8px;
            }
            QHeaderView::section {
                background-color: transparent; color: #9C978C;
                padding: 8px 6px; border: none;
                border-bottom: 2px solid #33312A; font-weight: 700;
            }
            QProgressBar {
                background-color: #33312A; border: none;
                border-radius: 5px; height: 8px;
                text-align: center; color: transparent;
            }
            QProgressBar::chunk {
                background-color: #81B64C; border-radius: 5px;
            }
            QScrollBar:vertical {
                background-color: transparent; width: 9px; margin: 2px;
            }
            QScrollBar::handle:vertical {
                background-color: #45423A; border-radius: 4px; min-height: 25px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QScrollBar:horizontal {
                background-color: transparent; height: 9px; margin: 2px;
            }
            QScrollBar::handle:horizontal {
                background-color: #45423A; border-radius: 4px; min-width: 25px;
            }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
                width: 0px;
            }
        """)

    # Page indices in self.pages; nav order differs (analysis = Games).
    PAGE_HOME, PAGE_GAMES, PAGE_ANALYSIS = 0, 1, 2
    PAGE_HISTORY, PAGE_STATS, PAGE_SETTINGS, PAGE_ABOUT = 3, 4, 5, 6
    NAV_PAGES = (PAGE_HOME, PAGE_GAMES, PAGE_HISTORY, PAGE_STATS,
                 PAGE_SETTINGS, PAGE_ABOUT)

    def create_interface(self):
        central = QWidget()
        central.setObjectName("centralWidget")
        self.setCentralWidget(central)
        shell = QHBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # --- Sidebar (228px, approved mockup) ---
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(228)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 24, 16, 24)
        side.setSpacing(10)

        identity = QHBoxLayout()
        identity.setSpacing(10)
        logo = QLabel()
        self.sidebar_logo = logo
        logo.setFixedSize(40, 40)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = logo_pixmap(40)
        if not pixmap.isNull():
            logo.setPixmap(pixmap)
        else:
            logo.setText("♞")
        identity_text = QVBoxLayout()
        identity_text.setSpacing(1)
        app_name = QLabel("Chess Analyzer")
        app_name.setStyleSheet(
            "color:#ECE9E2; font-size:16px; font-weight:700;")
        self.app_subtitle_label = QLabel()
        self.app_subtitle_label.setObjectName("muted")
        self.bind_text(self.app_subtitle_label, "app_subtitle")
        identity_text.addWidget(app_name)
        identity_text.addWidget(self.app_subtitle_label)
        identity.addWidget(logo)
        identity.addLayout(identity_text, 1)
        side.addLayout(identity)
        side.addSpacing(22)

        nav_items = [
            ("⌂", "nav_home"), ("♞", "nav_games"), ("◷", "nav_history"),
            ("▦", "nav_stats"), ("⚙", "nav_settings"), ("i", "nav_about"),
        ]
        self.nav_buttons = []
        for index, (glyph, key) in enumerate(nav_items):
            button = QPushButton()
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setFixedHeight(46)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            # Glyph + localized label, refreshed on language switch.
            self._i18n_bindings.append(
                (button, "_set_nav_text", key, {"glyph": glyph}))
            button._set_nav_text = (
                lambda text, b=button, g=glyph: b.setText(
                    "{}   {}".format(g, text)))
            button.setText("{}   {}".format(glyph, self.t(key)))
            button.clicked.connect(
                lambda checked=False, i=index: self.switch_page(i))
            side.addWidget(button)
            self.nav_buttons.append(button)
        side.addStretch()

        # Language switch pinned at the sidebar bottom: فارسی | English
        lang_frame = QFrame()
        lang_frame.setObjectName("langSwitch")
        lang_frame.setFixedHeight(52)
        lang_row = QHBoxLayout(lang_frame)
        lang_row.setContentsMargins(6, 6, 6, 6)
        lang_row.setSpacing(4)
        self.language_buttons = {}
        for code, label in (("fa", "فارسی"), ("en", "English")):
            button = QPushButton(label)
            button.setObjectName("langButton")
            button.setCheckable(True)
            button.setChecked(code == self.lang)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, c=code: self.set_language(c))
            lang_row.addWidget(button, 1)
            self.language_buttons[button] = code
        side.addWidget(lang_frame)

        # --- Pages ---
        self.pages = QStackedWidget()
        self.pages.addWidget(self.dashboard_page())       # 0 home
        self.pages.addWidget(self.games_page())           # 1 games
        self.pages.addWidget(self.analysis_page())        # 2 report/review
        self.pages.addWidget(self.history_page())         # 3 history
        self.pages.addWidget(self.stats_page())           # 4 stats
        self.pages.addWidget(self.settings_page())        # 5 settings
        self.pages.addWidget(self.about_page())           # 6 about
        shell.addWidget(sidebar)
        shell.addWidget(self.pages, 1)
        self.switch_page(0)
        self._refresh_dynamic_texts()

    def switch_page(self, nav_index):
        """Sidebar navigation (0=Home ... 5=About)."""
        self._show_page(self.NAV_PAGES[nav_index])

    def _show_page(self, page_index):
        self.pages.setCurrentIndex(page_index)
        # Report/review belong to the Games section in the sidebar.
        active_nav = 1 if page_index == self.PAGE_ANALYSIS else (
            self.NAV_PAGES.index(page_index)
            if page_index in self.NAV_PAGES else 0)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == active_nav)

    # ==================================================
    # Dashboard / Home (approved mockup; no stat cards here)
    # ==================================================

    def dashboard_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 28, 36, 24)
        layout.setSpacing(14)

        header = QHBoxLayout()
        header_text = QVBoxLayout()
        header_text.setSpacing(4)
        self.greeting_label = QLabel()
        self.greeting_label.setObjectName("greeting")
        self.home_subtitle_label = QLabel()
        self.home_subtitle_label.setObjectName("muted")
        self.bind_text(self.home_subtitle_label, "home_subtitle")
        header_text.addWidget(self.greeting_label)
        header_text.addWidget(self.home_subtitle_label)
        header.addLayout(header_text, 1)
        self.new_analysis_button = QPushButton()
        self.new_analysis_button.setObjectName("primary")
        self.new_analysis_button.setFixedSize(264, 56)
        self.bind_text(self.new_analysis_button, "new_analysis")
        self.new_analysis_button.clicked.connect(
            lambda: self.switch_page(1))
        header.addWidget(self.new_analysis_button)
        layout.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(18)

        # Player card
        player_card = QFrame()
        player_card.setObjectName("panel")
        player_card.setFixedHeight(124)
        player_row = QHBoxLayout(player_card)
        player_row.setContentsMargins(24, 18, 24, 18)
        player_row.setSpacing(16)
        self.dashboard_avatar = QLabel("♞")
        self.dashboard_avatar.setFixedSize(64, 64)
        self.dashboard_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.dashboard_avatar.setStyleSheet(
            "background-color:#45423A; color:#FFFFFF; border-radius:14px;"
            " font-size:28px; font-weight:700;")
        player_text = QVBoxLayout()
        player_text.setSpacing(5)
        self.dashboard_player_name = QLabel()
        self.dashboard_player_name.setAlignment(
            Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter)
        self.dashboard_player_name.setStyleSheet(
            "color:#ECE9E2; font-size:21px; font-weight:700;")
        self.dashboard_player_meta = QLabel()
        self.dashboard_player_meta.setAlignment(
            Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter)
        self.dashboard_player_meta.setObjectName("muted")
        self.dashboard_player_games = QLabel()
        self.dashboard_player_games.setAlignment(
            Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter)
        self.dashboard_player_games.setStyleSheet(
            "color:#A5D66D; font-size:13px;")
        player_text.addWidget(self.dashboard_player_name)
        player_text.addWidget(self.dashboard_player_meta)
        player_text.addWidget(self.dashboard_player_games)
        player_row.addWidget(self.dashboard_avatar)
        player_row.addLayout(player_text, 1)
        cards.addWidget(player_card, 1)

        # Chess.com connect / download card
        connect_card = QFrame()
        connect_card.setObjectName("panel")
        connect_card.setFixedHeight(124)
        connect_layout = QVBoxLayout(connect_card)
        connect_layout.setContentsMargins(24, 16, 24, 16)
        connect_layout.setSpacing(10)
        connect_title = QLabel()
        connect_title.setObjectName("sectionTitle")
        self.bind_text(connect_title, "connect_account")
        connect_layout.addWidget(connect_title)
        connect_row = QHBoxLayout()
        connect_row.setSpacing(12)
        self.username_input = QLineEdit()
        self.username_input.setFixedHeight(48)
        self.bind_placeholder(self.username_input, "username_placeholder")
        self.username_input.returnPressed.connect(self.fetch_archives)
        self.fetch_button = QPushButton()
        self.fetch_button.setObjectName("primary")
        self.fetch_button.setFixedHeight(48)
        self.fetch_button.setMinimumWidth(158)
        self.bind_text(self.fetch_button, "download_games")
        self.fetch_button.clicked.connect(self.fetch_archives)
        connect_row.addWidget(self.username_input, 1)
        connect_row.addWidget(self.fetch_button)
        connect_layout.addLayout(connect_row)
        cards.addWidget(connect_card, 1)
        layout.addLayout(cards)

        # Archive picker + status (kept compact under the connect card)
        archive_row = QHBoxLayout()
        archive_row.setSpacing(12)
        archive_label = QLabel()
        archive_label.setObjectName("muted")
        self.bind_text(archive_label, "select_month")
        self.archive_combo = QComboBox()
        self.archive_combo.setFixedHeight(40)
        self.archive_combo.addItem(self.t("fetch_archives_first"), None)
        self.archive_combo.currentIndexChanged.connect(
            self.update_download_button)
        self.download_button = QPushButton()
        self.download_button.setFixedHeight(40)
        self.bind_text(self.download_button, "download_month")
        self.download_button.clicked.connect(self.download_selected_month)
        self.download_button.setEnabled(False)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedWidth(140)
        self.progress.hide()
        self.status_label = QLabel(self.t("ready_download"))
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        archive_row.addWidget(archive_label)
        archive_row.addWidget(self.archive_combo, 1)
        archive_row.addWidget(self.download_button)
        archive_row.addWidget(self.progress)
        layout.addLayout(archive_row)
        layout.addWidget(self.status_label)

        # Recent games table
        recent_card = QFrame()
        recent_card.setObjectName("panel")
        recent_layout = QVBoxLayout(recent_card)
        recent_layout.setContentsMargins(24, 18, 24, 14)
        recent_layout.setSpacing(8)
        recent_header = QHBoxLayout()
        recent_title = QLabel()
        recent_title.setObjectName("sectionTitle")
        recent_title.setStyleSheet(
            "color:#ECE9E2; font-size:20px; font-weight:700;")
        self.bind_text(recent_title, "recent_games")
        view_all = QPushButton()
        view_all.setObjectName("quiet")
        view_all.setStyleSheet(
            "background:transparent; border:none; color:#A5D66D;"
            " font-size:14px;")
        self.bind_text(view_all, "view_all")
        view_all.clicked.connect(lambda: self.switch_page(1))
        recent_header.addWidget(recent_title)
        recent_header.addStretch()
        recent_header.addWidget(view_all)
        recent_layout.addLayout(recent_header)
        self.recent_table = self._make_recent_table()
        recent_layout.addWidget(self.recent_table, 1)
        self.recent_empty_label = QLabel()
        self.recent_empty_label.setObjectName("muted")
        self.recent_empty_label.setWordWrap(True)
        self.bind_text(self.recent_empty_label, "no_games_yet")
        recent_layout.addWidget(self.recent_empty_label)
        layout.addWidget(recent_card, 1)
        return page

    def _make_recent_table(self):
        table = QTableWidget(0, 5)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        table.setShowGrid(False)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(46)
        table.cellDoubleClicked.connect(
            lambda row, col: self.open_selected_game(row, col))
        return table

    def _refresh_dashboard_player(self):
        if not hasattr(self, "greeting_label"):
            return
        name = self.connected_username or self.t("greeting_default_name")
        self.greeting_label.setText(self.t("greeting", name=name))
        if self.connected_username:
            self.dashboard_player_name.setText(self.connected_username)
            self.dashboard_avatar.setText(
                self.connected_username[0].upper())
            self.dashboard_avatar.setStyleSheet(
                "background-color:#81B64C; color:#FFFFFF;"
                " border-radius:14px; font-size:28px; font-weight:700;")
            self.dashboard_player_meta.setText(self.t("player_connected"))
            self.dashboard_player_games.setText(self.t(
                "games_downloaded",
                count=self.num(len(self.loaded_games))))
        else:
            self.dashboard_player_name.setText(
                self.t("player_not_connected"))
            self.dashboard_avatar.setText("♞")
            self.dashboard_avatar.setStyleSheet(
                "background-color:#45423A; color:#FFFFFF;"
                " border-radius:14px; font-size:28px; font-weight:700;")
            self.dashboard_player_meta.setText(
                self.t("player_connect_hint"))
            self.dashboard_player_games.setText(
                self.t("games_downloaded",
                       count=self.num(len(self.loaded_games)))
                if self.loaded_games else "")

    def _recent_game_rows(self):
        rows = []
        username = (self.connected_username or "").lower()
        for game in self.loaded_games:
            headers = game.headers
            white = str(headers.get("White", "?"))
            black = str(headers.get("Black", "?"))
            result = str(headers.get("Result", "*"))
            if username and white.lower() == username:
                opponent, outcome = black, {"1-0": "win", "0-1": "loss"}.get(
                    result, "draw" if result == "1/2-1/2" else "")
            elif username and black.lower() == username:
                opponent, outcome = white, {"0-1": "win", "1-0": "loss"}.get(
                    result, "draw" if result == "1/2-1/2" else "")
            else:
                opponent = "{} – {}".format(white, black)
                outcome = ""
            game_type = self._format_time_control(
                headers.get("TimeControl", "")) or str(
                headers.get("Event", "") or "—")
            accuracy = "—"
            if (self._summary_result and self.current_game is game):
                if username and black.lower() == username:
                    value = self._summary_result.get("black_accuracy")
                else:
                    value = self._summary_result.get("white_accuracy")
                if value is not None:
                    accuracy = self.num("{}%".format(value))
            rows.append((opponent, game_type, outcome, result, accuracy,
                         str(headers.get("Date", "—"))))
        return rows

    def _format_time_control(self, value):
        text = str(value or "").strip()
        match = re.fullmatch(r"(\d+)(?:\+(\d+))?", text)
        if not match:
            return text
        minutes = int(match.group(1)) // 60
        if match.group(2):
            return self.t("minutes_increment", n=self.num(minutes),
                          inc=self.num(match.group(2)))
        return self.t("minutes", n=self.num(minutes))

    def _fill_recent_tables(self):
        rows = self._recent_game_rows()
        outcome_text = {"win": self.t("win"), "loss": self.t("loss"),
                        "draw": self.t("draw")}
        outcome_color = {"win": "#95C95E", "loss": "#E0685C",
                         "draw": "#C9C4B8"}
        for table in (getattr(self, "recent_table", None),
                      getattr(self, "history_table", None)):
            if table is None:
                continue
            table.setRowCount(len(rows))
            for row, (opponent, game_type, outcome, result,
                      accuracy, date) in enumerate(rows):
                values = [opponent, game_type,
                          outcome_text.get(outcome, result),
                          accuracy, date]
                for col, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignVCenter |
                        (Qt.AlignmentFlag.AlignLeft if col == 0
                         else Qt.AlignmentFlag.AlignCenter))
                    if col == 0:
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                    if col == 2 and outcome in outcome_color:
                        item.setForeground(QColor(outcome_color[outcome]))
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                    table.setItem(row, col, item)
        if hasattr(self, "recent_empty_label"):
            self.recent_empty_label.setVisible(not rows)
            self.recent_table.setVisible(bool(rows))
        if hasattr(self, "history_empty_label"):
            self.history_empty_label.setVisible(not rows)
            self.history_table.setVisible(bool(rows))

    def games_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 34, 36, 30)
        layout.setSpacing(14)

        title = QLabel()
        title.setObjectName("greeting")
        self.bind_text(title, "games_title")
        subtitle = QLabel()
        subtitle.setObjectName("muted")
        self.bind_text(subtitle, "games_subtitle")

        toolbar = QHBoxLayout()
        import_button = QPushButton()
        self.bind_text(import_button, "import_pgn")
        import_button.clicked.connect(self.import_pgn)
        analyze_button = QPushButton()
        analyze_button.setObjectName("primary")
        self.bind_text(analyze_button, "analyze_selected")
        analyze_button.clicked.connect(self.open_selected_game)
        toolbar.addWidget(import_button)
        toolbar.addStretch()
        toolbar.addWidget(analyze_button)

        card = QFrame()
        card.setObjectName("panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 12, 18, 12)
        self.games_table = QTableWidget(0, 4)
        self.games_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self.games_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers)
        self.games_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self.games_table.setShowGrid(False)
        self.games_table.verticalHeader().setVisible(False)
        self.games_table.verticalHeader().setDefaultSectionSize(46)
        self.games_table.cellDoubleClicked.connect(self.open_selected_game)
        card_layout.addWidget(self.games_table)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addLayout(toolbar)
        layout.addWidget(card, 1)
        return page

    def history_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 34, 36, 30)
        layout.setSpacing(14)
        title = QLabel()
        title.setObjectName("greeting")
        self.bind_text(title, "history_title")
        subtitle = QLabel()
        subtitle.setObjectName("muted")
        self.bind_text(subtitle, "history_subtitle")
        card = QFrame()
        card.setObjectName("panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(24, 16, 24, 14)
        self.history_table = self._make_recent_table()
        card_layout.addWidget(self.history_table, 1)
        self.history_empty_label = QLabel()
        self.history_empty_label.setObjectName("muted")
        self.history_empty_label.setWordWrap(True)
        self.bind_text(self.history_empty_label, "history_empty")
        card_layout.addWidget(self.history_empty_label)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(card, 1)
        return page

    def stats_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 34, 36, 30)
        layout.setSpacing(16)
        title = QLabel()
        title.setObjectName("greeting")
        self.bind_text(title, "stats_title")
        subtitle = QLabel()
        subtitle.setObjectName("muted")
        self.bind_text(subtitle, "stats_subtitle")
        self.stats_games_label = QLabel()
        self.stats_games_label.setObjectName("muted")
        self.stats_empty_label = QLabel()
        self.stats_empty_label.setObjectName("muted")
        self.stats_empty_label.setWordWrap(True)
        self.bind_text(self.stats_empty_label, "stats_empty")

        accuracy_row = QHBoxLayout()
        accuracy_row.setSpacing(18)
        self.stats_value_labels = {}
        for key, label_key, object_name in (
                ("white_accuracy", "white_accuracy", "accuracyValue"),
                ("black_accuracy", "black_accuracy", "accuracyValueBlack"),
                ("quality", "overall_accuracy", "accuracyValue")):
            card = QFrame()
            card.setObjectName("panel")
            card.setFixedHeight(110)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(16, 12, 16, 12)
            value = QLabel("—")
            value.setObjectName(object_name)
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name = QLabel()
            name.setObjectName("statTitle")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.bind_text(name, label_key)
            card_layout.addWidget(value)
            card_layout.addWidget(name)
            self.stats_value_labels[key] = value
            accuracy_row.addWidget(card, 1)

        counts_grid = QGridLayout()
        counts_grid.setSpacing(12)
        for i, category in enumerate(CATEGORIES):
            card = QFrame()
            card.setObjectName("statCard")
            card.setFixedHeight(104)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(8, 10, 8, 8)
            card_layout.setSpacing(2)
            icon = QLabel()
            icon.setFixedSize(34, 34)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pixmap = quality_pixmap(category, 32)
            if not pixmap.isNull():
                icon.setPixmap(pixmap)
            value = QLabel("0")
            value.setObjectName("statValue")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name = QLabel()
            name.setObjectName("statTitle")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name.setWordWrap(True)
            self._bind_classification_name(name, category)
            card_layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(value)
            card_layout.addWidget(name)
            self.stats_value_labels[category] = value
            counts_grid.addWidget(card, i // 5, i % 5)

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addWidget(self.stats_games_label)
        layout.addWidget(self.stats_empty_label)
        layout.addLayout(accuracy_row)
        layout.addLayout(counts_grid)
        layout.addStretch()
        return page

    def _bind_classification_name(self, widget, category):
        self._i18n_bindings.append(
            (widget, "_set_classification", category, {}))
        widget._set_classification = (
            lambda _text, w=widget, c=category: w.setText(
                classification_name(c, self.lang)))
        widget.setText(classification_name(category, self.lang))
        return widget

    def about_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 34, 36, 30)
        layout.setSpacing(16)
        title = QLabel()
        title.setObjectName("greeting")
        self.bind_text(title, "about_title")
        card = QFrame()
        card.setObjectName("panel")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 24, 28, 24)
        card_layout.setSpacing(14)
        heading = QLabel()
        heading.setObjectName("sectionTitle")
        self.bind_text(heading, "about_heading")
        text = QLabel()
        text.setObjectName("muted")
        text.setWordWrap(True)
        self.bind_text(text, "about_text")
        # Logo beside the heading/text; fixed size keeps layout stable
        # across language switches.
        header = QHBoxLayout()
        header.setSpacing(18)
        self.about_logo = QLabel()
        self.about_logo.setFixedSize(84, 84)
        self.about_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = logo_pixmap(84)
        if not pixmap.isNull():
            self.about_logo.setPixmap(pixmap)
        else:
            self.about_logo.setText("♞")
        header_text = QVBoxLayout()
        header_text.setSpacing(8)
        header_text.addWidget(heading)
        header_text.addWidget(text)
        header.addWidget(self.about_logo)
        header.addLayout(header_text, 1)
        card_layout.addLayout(header)
        # Creator / GitHub / Telegram / donate.  IDs and links live in
        # ui/app_config.py (one place); empty values show a disabled
        # localized placeholder instead of an invented ID.
        rows = [
            ("about_creator", app_config.CREATOR_NAME, ""),
            ("about_github", app_config.GITHUB_ID, app_config.GITHUB_URL),
            ("about_telegram", app_config.TELEGRAM_ID,
             app_config.TELEGRAM_URL),
            ("about_twitter", app_config.TWITTER_ID,
             app_config.TWITTER_URL),
        ]
        self.about_buttons = {}
        for label_key, value, url in rows:
            row = QHBoxLayout()
            label = QLabel()
            label.setObjectName("infoLabel")
            label.setFixedWidth(140)
            self.bind_text(label, label_key)
            button = QPushButton()
            button.setObjectName("quiet")
            button.setMinimumWidth(260)
            if value:
                button.setText(value)
                if url:
                    button.clicked.connect(
                        lambda checked=False, u=url:
                        QDesktopServices.openUrl(QUrl(u)))
            else:
                self.bind_text(button, "about_placeholder")
                button.setEnabled(False)
            self.about_buttons[label_key] = button
            row.addWidget(label)
            row.addWidget(button)
            row.addStretch()
            card_layout.addLayout(row)
        # Crypto donation (USDT on Tron TRC20) with copy button.
        support = QLabel()
        support.setObjectName("muted")
        support.setWordWrap(True)
        support.setSizePolicy(QSizePolicy.Policy.Ignored,
                            QSizePolicy.Policy.Preferred)
        self.bind_text(support, "about_support")
        card_layout.addWidget(support)
        donate_row = QHBoxLayout()
        donate_label = QLabel()
        donate_label.setObjectName("infoLabel")
        donate_label.setFixedWidth(275)
        self.bind_text(donate_label, "about_usdt_label")
        self.donate_address_label = QLabel(
            app_config.DONATE_USDT_TRC20_ADDRESS)
        self.donate_address_label.setObjectName("infoLabel")
        self.donate_address_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse)
        self.donate_address_label.setLayoutDirection(Qt.LeftToRight)
        self.copy_address_button = QPushButton()
        self.copy_address_button.setObjectName("quiet")
        self.bind_text(self.copy_address_button, "about_copy_address")
        self.copy_address_button.clicked.connect(self._copy_donate_address)
        donate_row.addWidget(donate_label)
        donate_row.addWidget(self.donate_address_label)
        donate_row.addWidget(self.copy_address_button)
        donate_row.addStretch()
        card_layout.addLayout(donate_row)
        warning = QLabel()
        warning.setObjectName("muted")
        warning.setWordWrap(True)
        warning.setSizePolicy(QSizePolicy.Policy.Ignored,
                            QSizePolicy.Policy.Preferred)
        self.bind_text(warning, "about_usdt_warning")
        card_layout.addWidget(warning)
        layout.addWidget(title)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _copy_donate_address(self):
        QApplication.clipboard().setText(
            app_config.DONATE_USDT_TRC20_ADDRESS)
        # Brief "Copied!" feedback, then restore the localized label.
        self.copy_address_button.setText(tr("about_copied", self.lang))
        QTimer.singleShot(
            1500,
            lambda: self.copy_address_button.setText(
                tr("about_copy_address", self.lang)))

    def analysis_page(self):
        page = QWidget()
        root = QVBoxLayout(page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.analysis_views = QStackedWidget()
        self.analysis_views.addWidget(self.analysis_overview_page())
        self.analysis_views.addWidget(self.move_review_page())
        root.addWidget(self.analysis_views, 1)
        return page

    def analysis_overview_page(self):
        """Report page, matching the approved v2 mockup."""
        page = QWidget()
        # Board column left, report panel right in both languages.
        page.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        root = QHBoxLayout(page)
        root.setContentsMargins(28, 44, 28, 44)
        root.setSpacing(26)

        # --- Board column: player card / eval bar + board / player card
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(12)
        self.overview_black_card = self.create_player_card(
            "overview", "black")
        self.overview_white_card = self.create_player_card(
            "overview", "white")
        board_row = QHBoxLayout()
        board_row.setDirection(QHBoxLayout.Direction.LeftToRight)
        board_row.setSpacing(10)
        board_row.setContentsMargins(0, 0, 0, 0)
        self.overview_eval_bar = WinProbabilityBar()
        self.overview_eval_bar.setFixedWidth(28)
        self.overview_board = ChessBoard()
        self.overview_board_area = SquareBoardArea(self.overview_board)
        board_row.addWidget(self.overview_eval_bar)
        board_row.addWidget(self.overview_board_area, 1)
        left_layout.addWidget(self.overview_black_card)
        left_layout.addLayout(board_row, 1)
        left_layout.addWidget(self.overview_white_card)
        self.player_card_layouts["overview"] = left_layout

        # Hidden compatibility widgets (move list lives on review page).
        self.overview_move_table = QTableWidget(0, 3)
        self.overview_move_table.hide()
        self.overview_move_table.cellClicked.connect(
            self.handle_overview_move_click)
        self.overview_move_count = QLabel("0 / 0")
        self.overview_move_count.hide()
        self.summary_moments = QListWidget()
        self.summary_moments.hide()
        self.summary_moments.itemClicked.connect(self.open_summary_moment)
        self.quality_score_label = QLabel("—")
        self.quality_score_label.hide()

        # --- Report panel
        right = QWidget()
        self.report_panel = right
        right.setMinimumWidth(400)
        right.setMaximumWidth(540)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(14)

        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self.report_title = QLabel()
        self.report_title.setObjectName("heroTitle")
        self.report_title.setFixedHeight(38)
        title_row.addWidget(self.report_title, 1)
        self.header_cancel_button = QPushButton()
        self.header_cancel_button.setObjectName("quiet")
        self.bind_text(self.header_cancel_button, "cancel_analysis")
        self.header_cancel_button.setEnabled(False)
        self.header_cancel_button.clicked.connect(self.cancel_analysis)
        self.cancel_analysis_buttons.append(self.header_cancel_button)
        title_row.addWidget(self.header_cancel_button)
        right_layout.addLayout(title_row)

        self.report_subtitle = QLabel()
        self.report_subtitle.setObjectName("muted")
        self.report_subtitle.setWordWrap(True)
        self.report_subtitle.setFixedHeight(34)
        right_layout.addWidget(self.report_subtitle)

        self.game_info_label = QLabel()
        self.game_info_label.setObjectName("muted")
        self.game_info_label.setFixedHeight(20)
        right_layout.addWidget(self.game_info_label)

        self.full_analysis_status = QLabel()
        self.full_analysis_status.setObjectName("muted")
        self.full_analysis_status.setFixedHeight(20)
        right_layout.addWidget(self.full_analysis_status)
        self.summary_progress = QProgressBar()
        self.summary_progress.setRange(0, 100)
        self.summary_progress.setFixedHeight(8)
        right_layout.addWidget(self.summary_progress)

        # Both accuracies (mockup cards)
        accuracy_row = QHBoxLayout()
        accuracy_row.setSpacing(16)
        self.stat_value_labels = {}
        for key, label_key, object_name in (
                ("white_accuracy", "white_accuracy", "accuracyValue"),
                ("black_accuracy", "black_accuracy",
                 "accuracyValueBlack")):
            card = QFrame()
            card.setObjectName("panel")
            card.setFixedHeight(96)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(12, 10, 12, 10)
            card_layout.setSpacing(0)
            value = QLabel("—")
            value.setObjectName(object_name)
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name = QLabel()
            name.setObjectName("statTitle")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.bind_text(name, label_key)
            card_layout.addWidget(value)
            card_layout.addWidget(name)
            self.stat_value_labels[key] = value
            accuracy_row.addWidget(card, 1)
        right_layout.addLayout(accuracy_row)

        # All 10 classification counts with PNG icons (5 x 2)
        counts_grid = QGridLayout()
        counts_grid.setSpacing(10)
        for i, category in enumerate(CATEGORIES):
            card = QFrame()
            card.setObjectName("statCard")
            card.setFixedHeight(96)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(6, 9, 6, 7)
            card_layout.setSpacing(1)
            icon = QLabel()
            icon.setFixedSize(34, 34)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pixmap = quality_pixmap(category, 32)
            if not pixmap.isNull():
                icon.setPixmap(pixmap)
            value = QLabel("0")
            value.setObjectName("statValue")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name = QLabel()
            name.setObjectName("statTitle")
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name.setWordWrap(True)
            self._bind_classification_name(name, category)
            card_layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignCenter)
            card_layout.addWidget(value)
            card_layout.addWidget(name)
            self.stat_value_labels[category] = value
            counts_grid.addWidget(card, i // 5, i % 5)
        right_layout.addLayout(counts_grid)

        # Evaluation graph
        chart_card = QFrame()
        chart_card.setObjectName("panel")
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(18, 14, 18, 12)
        chart_layout.setSpacing(6)
        chart_title = QLabel()
        chart_title.setObjectName("sectionTitle")
        self.bind_text(chart_title, "eval_trend")
        chart_layout.addWidget(chart_title)
        self.analysis_chart = EvaluationChart()
        self.analysis_chart.setMinimumHeight(110)
        self.analysis_chart.setMaximumHeight(170)
        self.analysis_chart.position_clicked.connect(self.go_to_position)
        chart_layout.addWidget(self.analysis_chart, 1)
        right_layout.addWidget(chart_card, 1)

        # Key moment
        moment_card = QFrame()
        moment_card.setObjectName("panel")
        moment_card.setFixedHeight(88)
        moment_row = QHBoxLayout(moment_card)
        moment_row.setContentsMargins(20, 14, 20, 14)
        moment_row.setSpacing(14)
        self.key_moment_icon = QLabel()
        self.key_moment_icon.setFixedSize(42, 42)
        self.key_moment_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        moment_text = QVBoxLayout()
        moment_text.setSpacing(4)
        self.key_moment_title = QLabel()
        self.key_moment_title.setStyleSheet(
            "color:#ECE9E2; font-size:17px; font-weight:700;")
        self.best_move_summary = QLabel()
        self.best_move_summary.setObjectName("muted")
        self.best_move_summary.setWordWrap(True)
        moment_text.addWidget(self.key_moment_title)
        moment_text.addWidget(self.best_move_summary)
        moment_row.addWidget(self.key_moment_icon)
        moment_row.addLayout(moment_text, 1)
        right_layout.addWidget(moment_card)

        self.review_button = QPushButton()
        self.review_button.setObjectName("primary")
        self.review_button.setFixedHeight(64)
        self.bind_text(self.review_button, "review_moves_cta")
        self.review_button.clicked.connect(
            lambda: self.analysis_views.setCurrentIndex(1))
        right_layout.addWidget(self.review_button)

        root.addWidget(left, 11)
        root.addWidget(self._panel_scroll(right), 9)
        return page

    @staticmethod
    def _panel_scroll(panel, width=None):
        """Side panel that scrolls vertically on short windows instead
        of overlapping; at normal sizes it never scrolls."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        if width:
            scroll.setFixedWidth(width)
        scroll.setWidget(panel)
        return scroll

    def handle_overview_move_click(self, row, column):
        if column == 0:
            return
        position = row * 2 + (1 if column == 1 else 2)
        if position <= len(self.current_moves):
            self.go_to_position(position)

    
    
    
    def move_review_page(self):
        """Move-by-move review, matching the approved v2 mockup.

        Board-first: big square board, slim side panel, navigation
        buttons directly UNDER the board.  Every row has a fixed height
        and label/value sit exactly opposite each other, so navigating
        moves never shifts the layout.
        """
        page = QWidget()
        page.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        main = QHBoxLayout(page)
        main.setDirection(QHBoxLayout.Direction.LeftToRight)
        main.setContentsMargins(28, 24, 28, 24)
        main.setSpacing(24)

        # --- Board column
        board_column = QWidget()
        board_layout = QVBoxLayout(board_column)
        board_layout.setContentsMargins(0, 0, 0, 0)
        board_layout.setSpacing(8)

        self.review_black_card = self.create_player_card("review", "black")
        self.review_white_card = self.create_player_card("review", "white")

        board_row = QHBoxLayout()
        board_row.setDirection(QHBoxLayout.Direction.LeftToRight)
        board_row.setSpacing(10)
        board_row.setContentsMargins(0, 0, 0, 0)
        self.win_probability_bar = WinProbabilityBar()
        self.win_probability_bar.setFixedWidth(28)
        self.chess_board = ChessBoard()
        self.chess_board.square_clicked.connect(self.handle_square_click)
        self.board_area = SquareBoardArea(self.chess_board)
        board_row.addWidget(self.win_probability_bar)
        board_row.addWidget(self.board_area, 1)

        # Navigation directly under the board, fixed height/position.
        nav = QHBoxLayout()
        nav.setSpacing(10)
        nav.setContentsMargins(0, 0, 0, 0)
        self.first_button = QPushButton("|◀")
        self.previous_button = QPushButton("◀")
        self.next_button = QPushButton("▶")
        self.last_button = QPushButton("▶|")
        self.bind_tooltip(self.first_button, "nav_first")
        self.bind_tooltip(self.previous_button, "nav_prev")
        self.bind_tooltip(self.next_button, "nav_next")
        self.bind_tooltip(self.last_button, "nav_last")
        self.first_button.clicked.connect(lambda: self.go_to_position(0))
        self.previous_button.clicked.connect(self.previous_position)
        self.next_button.clicked.connect(self.next_position)
        self.last_button.clicked.connect(
            lambda: self.go_to_position(len(self.current_moves)))
        for button in (self.first_button, self.previous_button,
                       self.next_button, self.last_button):
            button.setObjectName(
                "navMoveNext" if button is self.next_button else "navMove")
            button.setFixedHeight(48)
            button.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            nav.addWidget(button, 1)
        self.review_nav_layout = nav

        board_layout.addWidget(self.review_black_card)
        board_layout.addLayout(board_row, 1)
        board_layout.addLayout(nav)
        board_layout.addWidget(self.review_white_card)
        self.player_card_layouts["review"] = board_layout

        # --- Slim side panel
        info_panel = QFrame()
        self.info_panel = info_panel
        info_panel.setMinimumWidth(370)
        info_panel.setMaximumWidth(442)
        info_panel.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        info = QVBoxLayout(info_panel)
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(10)

        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        heading = QLabel()
        heading.setStyleSheet(
            "color:#ECE9E2; font-size:24px; font-weight:700;")
        heading.setFixedHeight(34)
        self.bind_text(heading, "review_title")
        self.back_to_report_button = QPushButton()
        self.back_to_report_button.setObjectName("quiet")
        self.bind_text(self.back_to_report_button, "back_to_report")
        self.back_to_report_button.clicked.connect(
            lambda: self.analysis_views.setCurrentIndex(0))
        title_row.addWidget(heading, 1)
        title_row.addWidget(self.back_to_report_button)
        info.addLayout(title_row)

        self.review_accuracy_label = QLabel()
        self.review_accuracy_label.setObjectName("muted")
        self.review_accuracy_label.setFixedHeight(20)
        info.addWidget(self.review_accuracy_label)

        # Classification banner (no icon strip in review — Mahdi's rule)
        self.move_quality_label = QLabel()
        self.move_quality_label.setObjectName("qualityBadge")
        self.move_quality_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter)
        self.move_quality_label.setFixedHeight(54)
        info.addWidget(self.move_quality_label)

        # Info card: fixed-height rows, label/value exactly opposite.
        info_card = QFrame()
        info_card.setObjectName("infoCard")
        info_card.setFixedHeight(208)
        card_layout = QVBoxLayout(info_card)
        card_layout.setContentsMargins(18, 10, 18, 10)
        card_layout.setSpacing(0)

        def info_row(label_key, value_name, value_object="infoValue",
                     height=38):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(12)
            label = QLabel()
            label.setObjectName("infoLabel")
            label.setFixedHeight(height)
            label.setAlignment(
                Qt.AlignmentFlag.AlignVCenter |
                Qt.AlignmentFlag.AlignLeft)
            self.bind_text(label, label_key)
            value = QLabel("—")
            value.setObjectName(value_object)
            value.setFixedHeight(height)
            value.setAlignment(
                Qt.AlignmentFlag.AlignVCenter |
                Qt.AlignmentFlag.AlignRight)
            value.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            setattr(self, value_name, value)
            row.addWidget(label)
            row.addStretch()
            row.addWidget(value)
            card_layout.addLayout(row)
            return value

        def divider():
            line = QFrame()
            line.setObjectName("divider")
            line.setFixedHeight(1)
            card_layout.addWidget(line)

        info_row("played_move", "played_move_value")
        divider()
        info_row("evaluation", "eval_value")
        divider()
        info_row("best_move", "best_move_value", "infoValueGreen")
        divider()
        info_row("best_branch_eval", "best_branch_eval_value",
                 "infoValueGreen")
        # Engine branch: label and SAN sequence opposite, one fixed row.
        branch_row = QHBoxLayout()
        branch_row.setSpacing(12)
        branch_label = QLabel()
        branch_label.setObjectName("muted")
        branch_label.setFixedHeight(26)
        branch_label.setAlignment(
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.bind_text(branch_label, "engine_branch")
        self.engine_branch_value = QLabel("—")
        self.engine_branch_value.setObjectName("branchValue")
        self.engine_branch_value.setFixedHeight(26)
        self.engine_branch_value.setAlignment(
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self.engine_branch_value.setLayoutDirection(
            Qt.LayoutDirection.LeftToRight)
        branch_row.addWidget(branch_label)
        branch_row.addStretch()
        branch_row.addWidget(self.engine_branch_value)
        card_layout.addLayout(branch_row)
        info.addWidget(info_card)

        # Secondary fixed-height details (explanation / loss / status)
        self.explanation_label = QLabel("")
        self.explanation_label.setObjectName("muted")
        self.explanation_label.setWordWrap(True)
        self.explanation_label.setFixedHeight(38)
        info.addWidget(self.explanation_label)
        detail_row = QHBoxLayout()
        self.position_label = QLabel()
        self.position_label.setObjectName("muted")
        self.position_label.setFixedHeight(20)
        self.review_position_label = self.position_label
        self.move_loss_label = QLabel()
        self.move_loss_label.setObjectName("muted")
        self.move_loss_label.setFixedHeight(20)
        detail_row.addWidget(self.position_label, 1)
        detail_row.addWidget(self.move_loss_label)
        info.addLayout(detail_row)
        self.analysis_status = QLabel()
        self.analysis_status.setObjectName("muted")
        self.analysis_status.setFixedHeight(20)
        info.addWidget(self.analysis_status)

        # Engine lines (select / double-click to play a branch)
        self.lines_label = QLabel()
        self.lines_label.hide()
        self.variation_list = QListWidget()
        self.variation_list.setFixedHeight(40)
        self.variation_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.variation_list.itemClicked.connect(self.select_variation_line)
        self.variation_list.itemDoubleClicked.connect(
            self.play_variation_line)
        self.bind_tooltip(self.variation_list, "variation_tooltip")
        info.addWidget(self.variation_list)
        variation_buttons = QHBoxLayout()
        variation_buttons.setSpacing(8)
        self.variation_back_button = QPushButton()
        self.variation_back_button.setObjectName("quiet")
        self.bind_text(self.variation_back_button, "variation_back")
        self.variation_back_button.clicked.connect(
            self.variation_step_back)
        self.return_mainline_button = QPushButton()
        self.return_mainline_button.setObjectName("quiet")
        self.bind_text(self.return_mainline_button, "return_mainline")
        self.return_mainline_button.clicked.connect(
            lambda: self.go_to_position(self.current_position))
        variation_buttons.addWidget(self.variation_back_button, 1)
        variation_buttons.addWidget(self.return_mainline_button, 1)
        info.addLayout(variation_buttons)

        # Single-position depth (separate from full-game analysis)
        depth_label = QLabel()
        depth_label.setObjectName("muted")
        depth_label.setFixedHeight(18)
        self.bind_text(depth_label, "depth_label")
        info.addWidget(depth_label)
        depth_row = QHBoxLayout()
        depth_row.setSpacing(8)
        self.depth_combo = QComboBox()
        self.depth_combo.setFixedHeight(38)
        self.analyze_position_button = QPushButton()
        self.analyze_position_button.setObjectName("quiet")
        self.analyze_position_button.setFixedHeight(38)
        self.bind_text(self.analyze_position_button, "analyze_position")
        self.analyze_position_button.clicked.connect(
            self.analyze_current_position)
        self.full_analysis_button = QPushButton()
        self.full_analysis_button.setObjectName("quiet")
        self.full_analysis_button.setFixedHeight(38)
        self.bind_text(self.full_analysis_button, "reanalyze_game")
        self.full_analysis_button.clicked.connect(
            self.start_full_game_analysis)
        self.review_cancel_button = QPushButton()
        self.review_cancel_button.setObjectName("quiet")
        self.review_cancel_button.setFixedHeight(38)
        self.bind_text(self.review_cancel_button, "cancel_analysis")
        self.review_cancel_button.setEnabled(False)
        self.review_cancel_button.clicked.connect(self.cancel_analysis)
        self.cancel_analysis_buttons.append(self.review_cancel_button)
        depth_row.addWidget(self.depth_combo, 1)
        depth_row.addWidget(self.analyze_position_button, 1)
        depth_row.addWidget(self.full_analysis_button, 1)
        depth_row.addWidget(self.review_cancel_button)
        info.addLayout(depth_row)

        # Evaluation chart (compact, fixed height)
        # Chart lives on the report page (mockup); kept hidden here so
        # live updates during analysis still have a target.
        self.review_chart = EvaluationChart()
        self.review_chart.hide()
        self.review_chart.position_clicked.connect(self.go_to_position)

        # Moves list: fixed-height card area, rows never resize it.
        moves_heading = QLabel()
        moves_heading.setObjectName("sectionTitle")
        moves_heading.setFixedHeight(26)
        self.bind_text(moves_heading, "game_moves")
        info.addWidget(moves_heading)
        moves_card = QFrame()
        moves_card.setObjectName("infoCard")
        moves_layout = QVBoxLayout(moves_card)
        moves_layout.setContentsMargins(10, 6, 10, 6)
        self.move_table = QTableWidget(0, 3)
        self.move_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents)
        self.move_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        self.move_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch)
        self.move_table.verticalHeader().setVisible(False)
        self.move_table.verticalHeader().setDefaultSectionSize(40)
        self.move_table.setMinimumHeight(108)
        self.move_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.move_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectItems)
        self.move_table.setShowGrid(False)
        self.move_table.cellClicked.connect(self.handle_move_table_click)
        moves_layout.addWidget(self.move_table)
        info.addWidget(moves_card, 1)

        main.addWidget(board_column, 1)
        main.addWidget(self._panel_scroll(info_panel, width=442))
        return page

    def create_player_card(self, view, color):
        """Player card (mockup): avatar, name/rating, result chip."""
        is_white = color == "white"
        card = QFrame()
        card.setObjectName("playerCard")
        card.setFixedHeight(62)
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(12)
        avatar = QLabel("♔" if is_white else "♚")
        avatar.setObjectName("playerAvatar")
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setFixedSize(42, 42)
        details = QVBoxLayout()
        details.setSpacing(1)
        name = QLabel(self.t("white_player" if is_white
                             else "black_player"))
        name.setAlignment(Qt.AlignmentFlag.AlignLeading |
                          Qt.AlignmentFlag.AlignVCenter)
        name.setObjectName("playerName")
        name.setFixedHeight(22)
        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        meta = QLabel(self.t("rating_unknown"))
        meta.setObjectName("playerMeta")
        captured = QLabel("")
        captured.setObjectName("playerMeta")
        meta_row.addWidget(meta)
        meta_row.addWidget(captured)
        meta_row.addStretch()
        details.addWidget(name)
        details.addLayout(meta_row)
        result = QLabel(self.t("waiting_game"))
        result.setObjectName("playerResult")
        result.setAlignment(Qt.AlignmentFlag.AlignCenter)
        result.setMinimumWidth(92)
        result.setFixedHeight(30)
        layout.addWidget(avatar)
        layout.addLayout(details, 1)
        # Flip control centered above the board: present in both
        # cards, shown only on whichever card is on top.
        flip_control = self._make_flip_control()
        layout.addWidget(flip_control)
        layout.addStretch(1)
        layout.addWidget(result)
        self.player_widgets[view][color] = {
            "card": card, "avatar": avatar, "name": name,
            "meta": meta, "result": result, "captured": captured,
            "flip_control": flip_control,
        }
        # Initially Black is on top (White view).
        flip_control.setVisible(color == "black")
        return card

    def _update_captured_pieces(self, board):
        initial = {
            chess.PAWN: 8, chess.KNIGHT: 2, chess.BISHOP: 2,
            chess.ROOK: 2, chess.QUEEN: 1,
        }
        values = {
            chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
            chess.ROOK: 5, chess.QUEEN: 9,
        }
        glyphs = {
            chess.QUEEN: "♛", chess.ROOK: "♜", chess.BISHOP: "♝",
            chess.KNIGHT: "♞", chess.PAWN: "♟",
        }
        material = {"white": 0, "black": 0}
        captured_text = {}
        for color_name, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            opponent = not color
            pieces = []
            for piece_type in (chess.QUEEN, chess.ROOK, chess.BISHOP,
                               chess.KNIGHT, chess.PAWN):
                missing = initial[piece_type] - len(
                    board.pieces(piece_type, opponent)
                )
                pieces.extend([glyphs[piece_type]] * max(0, missing))
            captured_text[color_name] = "".join(pieces)
            material[color_name] = sum(
                values[pt] * len(board.pieces(pt, color)) for pt in values
            )
        diff = material["white"] - material["black"]
        for view in ("overview", "review"):
            for color_name in ("white", "black"):
                widgets = self.player_widgets.get(view, {}).get(color_name)
                if not widgets or "captured" not in widgets:
                    continue
                text = captured_text[color_name]
                if color_name == "white" and diff > 0:
                    text = f"{text}  +{diff}".strip()
                if color_name == "black" and diff < 0:
                    text = f"{text}  +{-diff}".strip()
                widgets["captured"].setText(text)

    def update_player_cards(self):
        """Player info from PGN headers, identical on report and review."""
        if self.current_game is None:
            for view in ("overview", "review"):
                for color, widgets in self.player_widgets.get(
                        view, {}).items():
                    widgets["name"].setText(self.t(
                        "white_player" if color == "white"
                        else "black_player"))
                    widgets["meta"].setText(self.t("rating_unknown"))
                    widgets["result"].setText(self.t("waiting_game"))
                    widgets["result"].setProperty("outcome", "")
                    widgets["avatar"].setProperty("winner", "false")
                    widgets["result"].style().unpolish(widgets["result"])
                    widgets["result"].style().polish(widgets["result"])
                    widgets["avatar"].style().unpolish(widgets["avatar"])
                    widgets["avatar"].style().polish(widgets["avatar"])
            return
        headers = self.current_game.headers

        def get_header_value(key, default=""):
            value = headers.get(key, default)
            if value is None:
                return default
            value = str(value).strip()
            return default if value in ("", "?", "-", "—") else value

        players = {
            "white": {
                "name": get_header_value("White", self.t("white_player")),
                "elo": get_header_value("WhiteElo", ""),
                "title": get_header_value("WhiteTitle", ""),
            },
            "black": {
                "name": get_header_value("Black", self.t("black_player")),
                "elo": get_header_value("BlackElo", ""),
                "title": get_header_value("BlackTitle", ""),
            },
        }
        result = get_header_value("Result", "*")
        if result == "1-0":
            outcomes = {"white": "win", "black": "loss"}
        elif result == "0-1":
            outcomes = {"white": "loss", "black": "win"}
        elif result == "1/2-1/2":
            outcomes = {"white": "draw", "black": "draw"}
        else:
            outcomes = {"white": "", "black": ""}
        result_text = {
            "win": self.t("won_game"), "loss": self.t("lost_game"),
            "draw": self.t("draw"), "": self.t("game_in_progress"),
        }
        for color, player in players.items():
            name, elo, title = (player["name"], player["elo"],
                                player["title"])
            meta_parts = []
            if title:
                meta_parts.append(title)
            meta_parts.append(
                self.t("rating", elo=self.num(elo)) if elo
                else self.t("rating_not_recorded"))
            meta_text = "  •  ".join(meta_parts)
            avatar_text = name[0].upper() if name else (
                "♔" if color == "white" else "♚")
            for view in ("overview", "review"):
                widgets = self.player_widgets.get(view, {}).get(color)
                if widgets is None:
                    continue
                widgets["name"].setText(name)
                widgets["meta"].setText(meta_text)
                widgets["result"].setText(result_text[outcomes[color]])
                widgets["result"].setProperty("outcome", outcomes[color])
                widgets["avatar"].setText(avatar_text)
                widgets["avatar"].setProperty(
                    "winner",
                    "true" if outcomes[color] == "win" else "false")
                for widget in (widgets["result"], widgets["avatar"]):
                    widget.style().unpolish(widget)
                    widget.style().polish(widget)

    def update_player_card_order(self):
        for view, layout in self.player_card_layouts.items():
            white_widgets = self.player_widgets[view].get("white")
            black_widgets = self.player_widgets[view].get("black")
            if not white_widgets or not black_widgets:
                continue
            white_card = white_widgets["card"]
            black_card = black_widgets["card"]
            layout.removeWidget(white_card)
            layout.removeWidget(black_card)
            if self.board_flipped:
                top_card, bottom_card = white_card, black_card
            else:
                top_card, bottom_card = black_card, white_card
            # Board column is [top card, board row, (nav), bottom card].
            layout.insertWidget(0, top_card)
            layout.addWidget(bottom_card)
            # Flip control only on the top card, above the board.
            top_widgets = white_widgets if self.board_flipped \
                else black_widgets
            bottom_widgets = black_widgets if self.board_flipped \
                else white_widgets
            if "flip_control" in top_widgets:
                top_widgets["flip_control"].setVisible(True)
            if "flip_control" in bottom_widgets:
                bottom_widgets["flip_control"].setVisible(False)

    def settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 34, 36, 30)
        layout.setSpacing(16)
        title = QLabel()
        title.setObjectName("greeting")
        self.bind_text(title, "settings_title")
        layout.addWidget(title)
        panel = QFrame()
        panel.setObjectName("panel")
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(24, 20, 24, 20)
        panel_layout.setSpacing(12)
        lang_row = QHBoxLayout()
        lang_label = QLabel()
        lang_label.setObjectName("sectionTitle")
        self.bind_text(lang_label, "settings_language")
        lang_row.addWidget(lang_label)
        lang_row.addStretch()
        for code, label in (("fa", "فارسی"), ("en", "English")):
            button = QPushButton(label)
            button.setObjectName("quiet")
            button.setCheckable(True)
            button.setChecked(code == self.lang)
            button.clicked.connect(
                lambda checked=False, c=code: self.set_language(c))
            lang_row.addWidget(button)
            self.language_buttons[button] = code
        panel_layout.addLayout(lang_row)
        for key in ("settings_engine", "settings_depths",
                    "settings_single_depth", "settings_cache",
                    "settings_log"):
            label = QLabel()
            label.setWordWrap(True)
            label.setObjectName("muted")
            self.bind_text(label, key)
            panel_layout.addWidget(label)
        self.cache_stats_label = QLabel("")
        self.cache_stats_label.setObjectName("muted")
        panel_layout.addWidget(self.cache_stats_label)
        clear_cache_button = QPushButton()
        clear_cache_button.setObjectName("quiet")
        self.bind_text(clear_cache_button, "clear_cache")
        clear_cache_button.clicked.connect(self._clear_position_cache)
        panel_layout.addWidget(clear_cache_button)
        layout.addWidget(panel)
        layout.addStretch()
        self._refresh_cache_stats()
        return page

    def _refresh_cache_stats(self):
        if hasattr(self, "cache_stats_label"):
            stats = self.position_cache.stats()
            self.cache_stats_label.setText(self.t(
                "cache_stats",
                entries=self.num(stats["entries"]),
                hits=self.num(stats["hits"])))

    def _clear_position_cache(self):
        self.position_cache.clear()
        self._refresh_cache_stats()

    # ==================================================
    # Download Worker Management
    # ==================================================

    def start_worker(
        self,
        mode,
        username,
        archive_url=None,
    ):

        if self.worker is not None:
            if self.worker.isRunning():
                return

        self.set_busy(True)

        self.worker = DownloadWorker(
            mode, username, archive_url, lang=self.lang)

        self.worker.result_ready.connect(
            self.handle_result
        )

        self.worker.error_occurred.connect(
            self.handle_error
        )

        self.worker.finished.connect(
            self.worker_finished
        )

        self.worker.start()

    def set_busy(self, busy):

        self.fetch_button.setEnabled(not busy)
        self.username_input.setEnabled(not busy)
        self.archive_combo.setEnabled(not busy)

        self.download_button.setEnabled(
            not busy
            and self.archive_combo.currentData() is not None
        )

        self.progress.setVisible(busy)

        if busy:
            self.status_label.setText(self.t("connecting_chesscom"))

    def update_download_button(self):

        if self.worker is not None and self.worker.isRunning():
            self.download_button.setEnabled(False)
            return

        self.download_button.setEnabled(
            self.archive_combo.currentData() is not None
        )

    def worker_finished(self):

        worker = self.worker
        self.worker = None

        self.set_busy(False)

        if worker is not None:
            worker.deleteLater()

    # ==================================================
    # Download Error Handler
    # ==================================================

    def handle_error(self, error):

        self.status_label.setText(self.t("operation_failed"))
        QMessageBox.critical(self, self.t("error"), str(error))

    # ==================================================
    # Fetch Archives
    # ==================================================

    def fetch_archives(self):

        username = (
            self.username_input.text()
            .strip()
            .lower()
        )

        if not username:
            QMessageBox.warning(
                self, self.t("error"), self.t("enter_username"))
            return

        if not re.fullmatch(r"[a-z0-9_-]+", username):
            QMessageBox.warning(
                self, self.t("error"),
                self.t("invalid_username_format"))
            return

        self.username_input.setText(username)

        self.archives = []
        self.archive_combo.clear()

        self.archive_combo.addItem(self.t("fetching_archives"), None)

        self.download_button.setEnabled(False)

        self.start_worker(
            "archives",
            username,
        )

    # ==================================================
    # Download Selected Month
    # ==================================================

    def download_selected_month(self):

        username = (
            self.username_input.text()
            .strip()
            .lower()
        )

        archive_url = self.archive_combo.currentData()

        if not username:
            QMessageBox.warning(
                self, self.t("error"), self.t("enter_username_short"))
            return

        if not archive_url:
            QMessageBox.warning(
                self, self.t("error"), self.t("select_month_first"))
            return

        self.start_worker(
            "download",
            username,
            archive_url,
        )

    # ==================================================
    # Handle Download Results
    # ==================================================

    def handle_result(self, result):

        if not isinstance(result, dict):
            self.handle_error(self.t("invalid_downloader_response"))
            return

        mode = result.get("mode")
        data = result.get("data")

        if mode == "archives":

            self.archives = data or []
            self.archive_combo.clear()

            if not self.archives:

                self.archive_combo.addItem(
                    self.t("no_archive_found"), None)

                self.download_button.setEnabled(False)

                self.status_label.setText(self.t("no_archive_for_user"))
                QMessageBox.information(
                    self, self.t("result"), self.t("no_public_archive"))

                return

            for url in self.archives:

                match = re.search(
                    r"/(\d{4})/(\d{2})$",
                    url,
                )

                if match:
                    year, month = match.groups()
                    label = f"{month} / {year}"
                else:
                    label = url

                self.archive_combo.addItem(label, url)

            self.download_button.setEnabled(True)

            self.connected_username = self.username_input.text().strip()
            self._refresh_dashboard_player()
            message = self.t("archives_found",
                             count=self.num(len(self.archives)))
            self.status_label.setText(message)
            QMessageBox.information(self, self.t("success"), message)

        elif mode == "download":

            if data is None:
                self.handle_error(self.t("pgn_not_downloaded"))
                return

            file_path = Path(data)

            if not file_path.exists():
                self.handle_error(
                    self.t("downloaded_file_missing", path=file_path))
                return

            def _announce(game_count):
                self.connected_username = (
                    self.username_input.text().strip())
                self._refresh_dashboard_player()
                self.status_label.setText(self.t(
                    "download_success_status", name=file_path.name,
                    count=self.num(game_count)))
                QMessageBox.information(
                    self, self.t("download_success_title"),
                    self.t("download_success_body",
                           count=self.num(game_count), path=file_path))

            self.load_pgn_into_table(file_path, on_done=_announce)

        else:
            self.handle_error(self.t("unknown_response"))

    # ==================================================
    # PGN Loading
    # ==================================================

    def load_pgn_into_table(self, file_path, on_done=None):
        """Load a PGN file in the background; the window stays responsive."""
        if self.pgn_load_worker is not None and self.pgn_load_worker.isRunning():
            QMessageBox.information(
                self, self.t("reading_file_title"),
                self.t("wait_reading"))
            return
        self.status_label.setText(self.t("reading_pgn"))
        worker = PgnLoadWorker(file_path, lang=self.lang)
        self.pgn_load_worker = worker

        def _done(payload):
            self._fill_games_table(payload["games"])
            count = len(payload["games"])
            skipped = payload.get("skipped", 0)
            message = self.t("games_count", count=self.num(count))
            if skipped:
                message += self.t("games_skipped",
                                  count=self.num(skipped))
            self.status_label.setText(message)
            if on_done is not None:
                on_done(count)

        def _failed(error):
            QMessageBox.critical(self, self.t("file_read_error"), str(error))

        def _finished():
            if self.pgn_load_worker is worker:
                self.pgn_load_worker = None
            worker.deleteLater()

        worker.result_ready.connect(_done)
        worker.error_occurred.connect(_failed)
        worker.finished.connect(_finished)
        worker.start()

    def _fill_games_table(self, games):
        self.loaded_games = games
        self.games_table.setRowCount(len(games))
        for row, game in enumerate(games):
            values = [
                game.headers.get("White", "?"),
                game.headers.get("Black", "?"),
                game.headers.get("Result", "*"),
                game.headers.get("Date", "?"),
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.games_table.setItem(row, col, item)
        self._fill_recent_tables()
        self._refresh_dashboard_player()
        self._show_page(self.PAGE_GAMES)

    # ==================================================
    # Manual PGN Import
    # ==================================================

    def import_pgn(self):
        if self.full_analysis_worker is not None and self.full_analysis_worker.isRunning():
            QMessageBox.information(
                self, self.t("analysis_running_title"),
                self.t("wait_analysis_end"))
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            self.t("choose_pgn_file"),
            "",
            "Chess PGN (*.pgn)",
        )
        if not file_path:
            return

        def _announce(count):
            QMessageBox.information(
                self, self.t("success"),
                self.t("pgn_loaded", count=self.num(count)))

        self.load_pgn_into_table(Path(file_path), on_done=_announce)


    # ==================================================
    # Open Selected Game
    # ==================================================

    def open_selected_game(self, row=None, column=None):
        if row is None:
            row = self.games_table.currentRow()
        if row < 0 or row >= len(self.loaded_games):
            QMessageBox.warning(self, self.t("select_game_title"),
                                self.t("select_game_table"))
            return
        if self.full_analysis_worker is not None and self.full_analysis_worker.isRunning():
            QMessageBox.information(self, self.t("analysis_running_title"),
                                        self.t("wait_analysis_finish"))
            return

        self.current_game = self.loaded_games[row]
        self.current_moves = list(self.current_game.mainline_moves())
        self.current_position = 0
        self.position_analysis_results = [None] * (len(self.current_moves) + 1)
        self.move_reviews = []
        self.analysis_chart.set_data([])
        self.analysis_chart.set_current_index(0)
        self.move_table.setRowCount(0)
        if hasattr(self, "overview_move_table"):
            self.overview_move_table.setRowCount(0)
        self.summary_moments.clear()
        self._summary_result = None
        self._summary_counts = {}
        self._key_moment_review = None
        self._report_state = "waiting"
        self.update_summary_cards({})
        self._refresh_report_texts()
        self.quality_score_label.setText("—")
        self.summary_progress.setValue(0)
        self.full_analysis_status.setText(self.t("ready_auto_depth"))

        self._refresh_game_info()
        self.update_player_cards()

        # تنظیم جای کارت‌ها بر اساس جهت فعلی صفحه
        self.update_player_card_order()

        self.analysis_views.setCurrentIndex(0)
        self._show_page(self.PAGE_ANALYSIS)
        self.go_to_position(0)
        self.start_full_game_analysis()

    def _refresh_game_info(self):
        if not hasattr(self, "game_info_label"):
            return
        if self.current_game is None:
            self.game_info_label.setText(self.t("select_game_first"))
            return
        headers = self.current_game.headers

        def _header(key):
            value = str(headers.get(key, "") or "").strip()
            return "" if value in ("?", "-", "—") else value

        white = _header("White") or self.t("white_player")
        black = _header("Black") or self.t("black_player")
        result = _header("Result") or "*"
        # Bidi isolates keep "1-0" and Latin names in order inside RTL.
        parts = ["\u2066{}  {}  {}\u2069".format(
                     white, self.t("versus"), black),
                 self.t("result_label",
                        result="\u2066{}\u2069".format(result))]
        opening, eco = _header("Opening"), _header("ECO")
        if opening or eco:
            parts.append("\u2066{}\u2069".format(
                " ".join(x for x in (eco, opening) if x)))
        if _header("TimeControl"):
            parts.append(self._format_time_control(
                _header("TimeControl")))
        self.game_info_label.setText("    •    ".join(parts))

    def _refresh_position_labels(self):
        if not hasattr(self, "position_label"):
            return
        position = self.current_position
        if self.is_variation_mode:
            label = self.t("branch_label",
                           sans=" ".join(self._variation_sans()))
        elif position == 0:
            label = self.t("start_position")
        else:
            label = self.t(
                "move_position",
                number=self.num((position + 1) // 2),
                player=self.t("white" if position % 2 == 1 else "black"))
        self.position_label.setText(label)

    def _refresh_report_texts(self):
        if not hasattr(self, "report_title"):
            return
        state = self._report_state
        if state == "ready" and self._summary_result:
            result = self._summary_result
            counts = result.get("counts", {})
            total = max(1, result.get(
                "total_moves", len(self.move_reviews)))
            self.report_title.setText(self.t("report_ready"))
            self.report_subtitle.setText(self.t(
                "report_summary", total=self.num(total),
                blunders=self.num(counts.get("blunder", 0)),
                mistakes=self.num(counts.get("mistake", 0)),
                brilliants=self.num(counts.get("brilliant", 0))))
        elif state == "analyzing":
            self.report_title.setText(self.t("report_analyzing"))
            if self._phase_state:
                key, kwargs = self._phase_state
                self.report_subtitle.setText(self.t(key, **kwargs))
            else:
                self.report_subtitle.setText(
                    self.t("report_subtitle_depths"))
        elif state == "cancelled":
            self.report_title.setText(self.t("analysis_cancelled_title"))
            self.report_subtitle.setText(
                self.t("analysis_cancelled_hint"))
        elif state == "failed":
            self.report_title.setText(self.t("analysis_incomplete"))
        elif self.current_game is not None:
            self.report_title.setText(self.t("report_ready_to_analyze"))
            self.report_subtitle.setText(self.t("report_subtitle_auto"))
        else:
            self.report_title.setText(self.t("review_game"))
            self.report_subtitle.setText(self.t("analysis_auto_starts"))
            self.game_info_label.setText(self.t("select_game_first"))
            self.full_analysis_status.setText(
                self.t("analysis_auto_starts"))
        # Key moment card
        review = self._key_moment_review
        if review:
            pixmap = quality_pixmap(review.get("category"), 40)
            if not pixmap.isNull():
                self.key_moment_icon.setPixmap(pixmap)
            player = self.t(
                "white" if review.get("player_color") == "white"
                else "black")
            self.key_moment_title.setText(self.t(
                "key_moment_title",
                number=self.num(review.get("move_number", "")),
                player=player))
            self.best_move_summary.setText(self.t(
                "best_move_summary",
                best=review.get("best_move") or "—",
                san=review.get("san") or "—"))
        else:
            self.key_moment_icon.clear()
            self.key_moment_title.setText(self.t("key_moment"))
            self.best_move_summary.setText(
                self.t("key_moment_none" if state == "ready"
                       else "key_moment_empty"))

    def _reset_review_info(self):
        if not hasattr(self, "played_move_value"):
            return
        self.played_move_value.setText("—")
        self.eval_value.setText("—")
        self.best_move_value.setText("—")
        self.best_branch_eval_value.setText("—")
        self.engine_branch_value.setText("—")
        self.move_loss_label.setText(self.t("eval_loss_empty"))
        self.explanation_label.setText("")
        self.set_move_quality_badge("good", self.t("waiting_analysis"))
        self.move_quality_label.setStyleSheet(
            "background:#3A382F; color:#ECE9E2; border:none; "
            "border-radius:12px; padding:8px 12px; "
            "font-size:18px; font-weight:700;")
        self.review_accuracy_label.setText(self.t(
            "review_accuracy", white="—", black="—"))
        self.position_label.setText(self.t("start_position"))
        self.analysis_status.setText(self.t("ready_analysis"))

    def go_to_position(self, position):
        if self.current_game is None:
            return
        position = max(0, min(position, len(self.current_moves)))
        self.is_variation_mode = False
        self.variation_moves = []
        self.pending_position_analysis = False
        previous_position = self.current_position
        animate_transition = abs(position - previous_position) == 1
        self.current_position = position
        board = self.current_game.board()
        for move in self.current_moves[:position]:
            board.push(move)
        self.current_board = board
        last_move = self.current_moves[position - 1] if position > 0 else None
        self.chess_board.set_position(board, last_move=last_move, animate=animate_transition)
        if hasattr(self, "overview_board"):
            self.overview_board.set_position(board, last_move=last_move, animate=animate_transition)
        if hasattr(self, "overview_move_count"):
            self.overview_move_count.setText(f"{position} / {len(self.current_moves)}")

        self._refresh_position_labels()
        self.analysis_chart.set_current_index(position)
        if hasattr(self, "review_chart"):
            self.review_chart.set_current_index(position)
        self._update_captured_pieces(board)
        self.show_cached_position_analysis(position)

        self.first_button.setEnabled(position > 0)
        self.previous_button.setEnabled(position > 0)
        self.next_button.setEnabled(position < len(self.current_moves))
        self.last_button.setEnabled(position < len(self.current_moves))

        if position > 0:
            row = (position - 1) // 2
            col = 1 if position % 2 == 1 else 2
            for table in (self.move_table,
                          getattr(self, "overview_move_table", None)):
                if table is not None and row < table.rowCount():
                    table.setCurrentCell(row, col)
                    item = table.item(row, col)
                    if item is not None:
                        table.scrollToItem(item)

    def previous_position(self):
        self.go_to_position(self.current_position - 1)

    def next_position(self):
        self.go_to_position(self.current_position + 1)

    def show_cached_position_analysis(self, position):

        if self.is_variation_mode:
            return

        if (
            0 <= position < len(self.position_analysis_results)
            and self.position_analysis_results[position] is not None
        ):
            self.handle_analysis_result(
                self.position_analysis_results[position]
            )
            self.analysis_status.setText(self.t(
                "analysis_ready_position",
                position=self.num(position)))
            return

        self.clear_analysis_result()

        if (
            self.full_analysis_worker is not None
            and self.full_analysis_worker.isRunning()
        ):
            self.analysis_status.setText(self.t("position_queued"))
        else:
            self.analysis_status.setText(
                self.t("no_analysis_position"))

    def toggle_board_orientation(self):

        self.board_flipped = not self.board_flipped

        for board in (
            getattr(self, "overview_board", None),
            getattr(self, "chess_board", None),
        ):

            if board is not None:
                board.set_flipped(self.board_flipped)

        self._refresh_flip_buttons()
        self.update_player_card_order()

    # ==================================================
    # Chessboard Click
    # ==================================================

    def handle_square_click(self, square):
        """Play legal moves on the review board as a separate analysis branch."""
        if self.current_game is None:
            return

        board = self.current_board.copy()
        if board.is_game_over():
            self.chess_board.clear_selection()
            self.analysis_status.setText(self.t("branch_game_over"))
            return

        selected = self.chess_board.selected_square
        clicked_piece = board.piece_at(square)

        if selected is None:
            if clicked_piece is None or clicked_piece.color != board.turn:
                self.chess_board.clear_selection()
                return
            targets = [
                move.to_square for move in board.legal_moves
                if move.from_square == square
            ]
            self.chess_board.select_square(square)
            self.chess_board.set_legal_moves(targets)
            return

        if square == selected:
            self.chess_board.clear_selection()
            return

        if clicked_piece is not None and clicked_piece.color == board.turn:
            targets = [
                move.to_square for move in board.legal_moves
                if move.from_square == square
            ]
            self.chess_board.select_square(square)
            self.chess_board.set_legal_moves(targets)
            return

        candidates = [
            move for move in board.legal_moves
            if move.from_square == selected and move.to_square == square
        ]
        if not candidates:
            self.chess_board.clear_selection()
            return

        move = candidates[0]
        if len(candidates) > 1 and any(candidate.promotion for candidate in candidates):
            promotion_names = {
                chess.QUEEN: self.t("piece_queen"),
                chess.ROOK: self.t("piece_rook"),
                chess.BISHOP: self.t("piece_bishop"),
                chess.KNIGHT: self.t("piece_knight"),
            }
            choices = [promotion_names[candidate.promotion] for candidate in candidates]
            choice, accepted = QInputDialog.getItem(
                self, self.t("promotion_title"),
                self.t("promotion_prompt"),
                choices, 0, False
            )
            if not accepted:
                self.chess_board.clear_selection()
                return
            move = next(
                candidate for candidate in candidates
                if promotion_names[candidate.promotion] == choice
            )

        san = board.san(move)
        board.push(move)
        self.current_board = board
        self.is_variation_mode = True
        self.variation_moves.append(move)

        self.chess_board.set_position(board, last_move=move, animate=True)
        self.chess_board.clear_selection()

        self._show_variation_state(san)

    def _variation_sans(self):
        board = self.current_game.board()
        for move in self.current_moves[:self.current_position]:
            board.push(move)
        sans = []
        for move in self.variation_moves:
            sans.append(board.san(move))
            board.push(move)
        return sans

    def _show_variation_state(self, last_san="",
                              restart_analysis=True):
        sans = self._variation_sans()
        self._refresh_position_labels()
        self._update_captured_pieces(self.current_board)
        self.clear_analysis_result()
        self.played_move_value.setText(
            last_san or (sans[-1] if sans else "—"))
        self.set_move_quality_badge("best", self.t("user_branch"))
        self.move_loss_label.setText(self.t("eval_loss_empty"))
        self.best_move_value.setText("…")
        self.analysis_status.setText(self.t("analyzing_branch"))
        if not restart_analysis:
            return
        self.pending_position_analysis = True
        if (
            self.full_analysis_worker is None
            or not self.full_analysis_worker.isRunning()
        ) and (
            self.analysis_worker is None
            or not self.analysis_worker.isRunning()
        ):
            self.analyze_current_position()

    def variation_step_back(self):
        if not self.is_variation_mode or not self.variation_moves:
            return
        self.variation_moves.pop()
        if not self.variation_moves:
            self.go_to_position(self.current_position)
            return
        board = self.current_game.board()
        for move in self.current_moves[:self.current_position]:
            board.push(move)
        for move in self.variation_moves:
            board.push(move)
        self.current_board = board
        self.chess_board.set_position(
            board, last_move=self.variation_moves[-1], animate=False
        )
        self._show_variation_state()

    def play_variation_line(self, item):
        index = self.variation_list.row(item)
        if not (0 <= index < len(self.analysis_results)):
            return
        result = self.analysis_results[index]
        move_uci = result.get("best_move_uci")
        if not move_uci:
            return
        try:
            move = chess.Move.from_uci(move_uci)
        except (ValueError, TypeError):
            return
        if move not in self.current_board.legal_moves:
            return
        san = self.current_board.san(move)
        board = self.current_board.copy()
        board.push(move)
        self.current_board = board
        self.is_variation_mode = True
        self.variation_moves.append(move)
        self.chess_board.set_position(board, last_move=move, animate=True)
        self.chess_board.clear_selection()
        self._show_variation_state(san)

    def clear_variation_display(self):
        self.analysis_results = []
        self.selected_variation_index = 0
        if hasattr(self, "variation_list"):
            self.variation_list.clear()
        if hasattr(self, "lines_label"):
            self.lines_label.setText(self.t("no_engine_line"))

    def select_variation_line(self, item):
        index = self.variation_list.row(item)
        if not (0 <= index < len(self.analysis_results)):
            return

        self.selected_variation_index = index
        result = self.analysis_results[index]
        move_uci = result.get("best_move_uci") or result.get("best_move")
        if not move_uci and result.get("pv"):
            try:
                move_uci = self.current_board.parse_san(result["pv"][0]).uci()
            except (ValueError, IndexError):
                move_uci = None

        boards = [getattr(self, "chess_board", None)]
        if not self.is_variation_mode:
            boards.append(getattr(self, "overview_board", None))
        for board_widget in boards:
            if board_widget is not None:
                board_widget.set_guidance(move_uci, None, f"L{index + 1}", "best")

    # ==================================================
    # Analysis
    # ==================================================

    def clear_analysis_result(self):
        for bar in (getattr(self, "win_probability_bar", None),
                    getattr(self, "overview_eval_bar", None)):
            if bar is not None:
                bar.set_evaluation(0, None)
        for board_widget in (getattr(self, "chess_board", None),
                             getattr(self, "overview_board", None)):
            if board_widget is not None:
                board_widget.set_guidance(None, None, "", "good")
        self._reset_review_info()
        self.lines_label.setText(self.t("next_suggested_line"))
        self.clear_variation_display()

    def analyze_current_position(self):
        if (
            self.full_analysis_worker is not None
            and self.full_analysis_worker.isRunning()
        ):
            self.pending_position_analysis = True
            return
        if self.current_game is None:
            QMessageBox.warning(
                self, self.t("analysis_title"),
                self.t("select_game_analyze"))
            return
        if self.analysis_worker is not None:
            if self.analysis_worker.isRunning():
                self.pending_position_analysis = True
                return
        self.pending_position_analysis = False
        depth = self.depth_combo.currentData()
        self.analysis_status.setText(self.t("engine_analyzing"))
        self.analysis_request_fen = self.current_board.fen()
        self.analysis_worker = AnalysisWorker(
            self.current_board, depth=depth, multipv=3,
            shared_engine=self.shared_engine)
        self.analysis_worker.result_ready.connect(
            self.handle_analysis_result)
        self.analysis_worker.error_occurred.connect(
            self.handle_analysis_error)
        self.analysis_worker.cancelled.connect(
            self.handle_analysis_cancelled)
        self.analysis_worker.finished.connect(self.analysis_finished)
        self._set_cancel_enabled(True)
        self.analysis_worker.start()

    def set_move_quality_badge(self, category, label=None):
        category = normalize_category(category)
        color = QUALITY_COLORS.get(category, "#81B64C")
        if label is None:
            label = classification_banner(category, self.lang)
        self.move_quality_label.setText(label)
        self.move_quality_label.setStyleSheet(
            "background:{}; color:#FFFFFF; border:none; "
            "border-radius:12px; padding:8px 12px; "
            "font-size:18px; font-weight:700;".format(color))

    @staticmethod
    def _format_eval(score, mate):
        if mate is not None:
            return "M{:+d}".format(mate) if mate else "M0"
        if score is None:
            return "—"
        pawns = score / 100.0
        return "{:+.2f}".format(pawns) if pawns else "0.00"

    def handle_analysis_result(self, results):
        if (
            self.analysis_request_fen is not None
            and self.analysis_worker is not None
            and self.analysis_request_fen != self.current_board.fen()
        ):
            return
        if not results:
            self.analysis_status.setText(self.t("engine_no_result"))
            return
        best = results[0]
        score, mate = best.get("score"), best.get("mate")
        evaluation = self._format_eval(score, mate)
        self.eval_value.setText(evaluation)
        for bar in (getattr(self, "win_probability_bar", None),
                    getattr(self, "overview_eval_bar", None)):
            if bar is not None:
                bar.set_evaluation(score, mate)

        review = None
        if (not self.is_variation_mode and self.current_position > 0
                and self.current_position - 1 < len(self.move_reviews)):
            review = self.move_reviews[self.current_position - 1]
        badge_square = None
        badge_category = "good"
        if review is not None:
            badge_square = self.current_moves[
                self.current_position - 1].to_square
            badge_category = review.get("category", "good")
        best_uci = best.get("best_move_uci") or best.get("best_move")
        boards = [getattr(self, "chess_board", None)]
        if not self.is_variation_mode:
            boards.append(getattr(self, "overview_board", None))
        for board_widget in boards:
            if board_widget is not None:
                # PNG classification badge on the moved piece.
                board_widget.set_guidance(
                    best_uci, badge_square,
                    badge_category if review is not None else "",
                    badge_category)

        if review is not None:
            self.set_move_quality_badge(review["category"])
            self.played_move_value.setText(review["san"])
            self.move_loss_label.setText(self.t(
                "eval_loss",
                loss="{:.2f}".format(review["loss"] / 100.0)))
            self.best_move_value.setText(review.get("best_move") or "—")
            # Best-branch eval: engine eval before the played move,
            # converted back to White's perspective.
            before = review.get("before_score")
            if before is not None and review.get(
                    "player_color") == "black":
                before = -before
            before_mate = review.get("before_mate")
            self.best_branch_eval_value.setText(
                self._format_eval(before, before_mate))
            branch = " ".join(review.get("best_pv") or [])
            self.engine_branch_value.setText(branch or "—")
            self.explanation_label.setText(explanation_text(
                review["category"], self.lang, san=review.get("san", ""),
                best_move=review.get("best_move") or "",
                wp_loss=review.get("wp_loss", 0.0),
                before_wp=review.get("before_wp", 50.0),
                after_wp=review.get("after_wp", 50.0),
                sacrifice=review.get("sacrifice", 0)))
        elif self.is_variation_mode:
            self.set_move_quality_badge("best", self.t("user_branch"))
            sans = self._variation_sans()
            self.played_move_value.setText(sans[-1] if sans else "—")
            self.move_loss_label.setText(self.t("eval_loss_empty"))
            self.best_move_value.setText(best.get("best_move") or "—")
            self.best_branch_eval_value.setText(evaluation)
            self.engine_branch_value.setText(
                " ".join(best.get("pv") or []) or "—")
            self.explanation_label.setText("")
        else:
            self.set_move_quality_badge("best", self.t("start_position"))
            self.played_move_value.setText("—")
            self.move_loss_label.setText(self.t("eval_loss_empty"))
            self.best_move_value.setText(best.get("best_move") or "—")
            self.best_branch_eval_value.setText(evaluation)
            self.engine_branch_value.setText(
                " ".join(best.get("pv") or []) or "—")
            self.explanation_label.setText("")

        self.analysis_results = list(results)
        self.selected_variation_index = 0
        self.variation_list.clear()
        lines = []
        for index, result in enumerate(self.analysis_results, start=1):
            if result.get("mate") is not None:
                score_text = "M{:+d}".format(result.get("mate"))
            elif result.get("score") is None:
                score_text = "—"
            else:
                score_text = "{:+.2f}".format(result["score"] / 100.0)
            pv = "  ".join(result.get("pv", []))
            lines.append("{}.  {}    {}".format(index, score_text, pv))
            self.variation_list.addItem(QListWidgetItem(
                "Line {}   |   {}   |   {}".format(
                    index, score_text, pv or "—")))
        self.lines_label.setText(
            "\n\n".join(lines) if lines else self.t("no_engine_line"))
        if self.variation_list.count():
            self.variation_list.setCurrentRow(0)

    def handle_analysis_error(self, error):
        self.analysis_status.setText(self.t("analysis_failed"))
        QMessageBox.critical(
            self, self.t("stockfish_error"), str(error))

    def analysis_finished(self):
        worker = self.analysis_worker
        self.analysis_worker = None
        if worker is not None:
            worker.deleteLater()
        if not (
            self.full_analysis_worker is not None
            and self.full_analysis_worker.isRunning()
        ):
            self._set_cancel_enabled(False)
        if self.pending_position_analysis and not self._closing:
            self.analyze_current_position()

    def handle_analysis_cancelled(self):
        self.analysis_status.setText(self.t("analysis_cancelled"))
        self.pending_position_analysis = False


    # ==================================================
    # Full Game Analysis
    # ==================================================

    def start_full_game_analysis(self):
        if self.current_game is None:
            QMessageBox.warning(self, self.t("full_analysis_title"),
                                self.t("select_game_analyze"))
            return
        if self.full_analysis_worker is not None and self.full_analysis_worker.isRunning():
            return
        if self.analysis_worker is not None and self.analysis_worker.isRunning():
            return

        # تحلیل کامل بازی همیشه با عمق ثابت ۱۵ شروع می‌شود.
        # هیچ پنجره‌ای برای انتخاب عمق نمایش داده نمی‌شود.
        analysis_depth = 15

        self.full_analysis_button.setEnabled(False)
        self.is_variation_mode = False
        self.variation_moves = []
        self._partial_evaluations = [0] * (len(self.current_moves) + 1)
        if hasattr(self, "review_chart"):
            self.review_chart.set_data([])
        self.position_analysis_results = [None] * (len(self.current_moves) + 1)
        self.move_reviews = []
        self.move_table.setRowCount(0)
        if hasattr(self, "overview_move_table"):
            self.overview_move_table.setRowCount(0)
        self.summary_moments.clear()
        self._summary_result = None
        self._summary_counts = {}
        self._key_moment_review = None
        self._report_state = "analyzing"
        self._phase_state = None
        self.update_summary_cards({})
        self.quality_score_label.setText("—")
        self.analysis_chart.set_data([])
        self.summary_progress.setValue(0)
        self.full_analysis_status.setText(self.t("phase_scan_start"))
        self._refresh_report_texts()
        self.review_button.setEnabled(True)

        self.full_analysis_worker = FullGameAnalysisWorker(
            self.current_game,
            depth=analysis_depth,
            profile="standard",
            shared_engine=self.shared_engine,
            cache=self.position_cache,
            lang=self.lang,
        )
        self.full_analysis_worker.progress_changed.connect(
            self.update_full_analysis_progress
        )
        self.full_analysis_worker.phase_changed.connect(
            self.update_full_analysis_phase
        )
        self.full_analysis_worker.position_ready.connect(
            self.handle_position_analysis_result
        )
        self.full_analysis_worker.move_review_ready.connect(
            self.handle_move_review_ready
        )
        self.full_analysis_worker.result_ready.connect(
            self.handle_full_analysis_result
        )
        self.full_analysis_worker.error_occurred.connect(
            self.handle_full_analysis_error
        )
        self.full_analysis_worker.cancelled.connect(
            self.handle_full_analysis_cancelled
        )
        self.full_analysis_worker.finished.connect(
            self.full_analysis_finished
        )
        self._set_cancel_enabled(True)
        self.full_analysis_worker.start()

    def handle_position_analysis_result(self, position, results):
        if 0 <= position < len(self.position_analysis_results):
            self.position_analysis_results[position] = results
            # Live evaluation graph while analysis is still running.
            if results and hasattr(self, "_partial_evaluations"):
                from ui.analysis_logic import chart_score
                if 0 <= position < len(self._partial_evaluations):
                    self._partial_evaluations[position] = chart_score(results[0])
                    self.analysis_chart.set_data(self._partial_evaluations)
                    if hasattr(self, "review_chart"):
                        self.review_chart.set_data(self._partial_evaluations)
            if position == self.current_position and not self.is_variation_mode:
                self.show_cached_position_analysis(position)

    def handle_move_review_ready(self, review):
        """Show partial classification results live during analysis."""
        move_index = review.get("move_index", -1)
        if move_index < 0:
            return
        while len(self.move_reviews) <= move_index:
            self.move_reviews.append(None)
        self.move_reviews[move_index] = review
        self._ensure_move_table_rows()
        self._set_move_table_item(review)
        from ui.analysis_logic import summarize_reviews
        summary = summarize_reviews(
            [r for r in self.move_reviews if r is not None]
        )
        self.update_summary_cards(summary["counts"], summary)

    def update_full_analysis_phase(self, phase):
        # Worker emits (translation_key, kwargs); render in current lang.
        if isinstance(phase, tuple) and len(phase) == 2:
            key, kwargs = phase
            kwargs = {k: (self.num(v) if isinstance(v, int) else v)
                      for k, v in kwargs.items()}
            self._phase_state = (key, kwargs)
            text = self.t(key, **kwargs)
        else:
            self._phase_state = None
            text = str(phase)
        self._full_analysis_phase = text
        self.full_analysis_status.setText(text)
        if self._report_state == "analyzing":
            self.report_subtitle.setText(text)

    def update_full_analysis_progress(self, progress):
        self.summary_progress.setValue(progress)
        if self._full_analysis_phase:
            self.full_analysis_status.setText(self._full_analysis_phase)

    def update_summary_cards(self, counts, result=None):
        counts = counts or {}
        self._summary_counts = counts
        if result is not None:
            self._summary_result = result
        result = self._summary_result
        for labels in (getattr(self, "stat_value_labels", {}),
                       getattr(self, "stats_value_labels", {})):
            for key in CATEGORIES:
                if key in labels:
                    value = counts.get(
                        key,
                        counts.get("missed_win", 0) if key == "miss" else 0)
                    labels[key].setText(self.num(value))
            if result:
                for key in ("white_accuracy", "black_accuracy"):
                    if key in labels and result.get(key) is not None:
                        labels[key].setText(
                            self.num("{}%".format(result[key])))
                if ("quality" in labels
                        and result.get("estimated_quality") is not None):
                    labels["quality"].setText(self.num(
                        "{}%".format(result["estimated_quality"])))
        if hasattr(self, "review_accuracy_label"):
            white = (self.num("{}%".format(result["white_accuracy"]))
                     if result and result.get("white_accuracy") is not None
                     else "—")
            black = (self.num("{}%".format(result["black_accuracy"]))
                     if result and result.get("black_accuracy") is not None
                     else "—")
            self.review_accuracy_label.setText(self.t(
                "review_accuracy", white=white, black=black))
        if hasattr(self, "stats_empty_label"):
            self.stats_empty_label.setVisible(result is None)
            self.stats_games_label.setText(self.t(
                "stats_games_loaded",
                count=self.num(len(self.loaded_games))))
        self._fill_recent_tables()

    def _ensure_move_table_rows(self):
        rows = (len(self.current_moves) + 1) // 2
        if self.move_table.rowCount() != rows:
            self.move_table.setRowCount(rows)
        overview = getattr(self, "overview_move_table", None)
        if overview is not None and overview.rowCount() != rows:
            overview.setRowCount(rows)
        for row in range(rows):
            for table in (self.move_table, overview):
                if table is None:
                    continue
                number = QTableWidgetItem(self.num(row + 1))
                number.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, 0, number)

    def _set_move_table_item(self, review):
        if not review:
            return
        move_index = review.get("move_index", -1)
        if move_index < 0:
            return
        row, col = move_index // 2, 1 + (move_index % 2)
        category = normalize_category(review.get("category"))
        text = "{}  {}".format(
            review["san"], classification_name(category, self.lang))
        for table in (self.move_table,
                      getattr(self, "overview_move_table", None)):
            if table is None or row >= table.rowCount():
                continue
            item = QTableWidgetItem(text)
            move_icon = quality_pixmap(category, 18)
            if not move_icon.isNull():
                item.setIcon(QIcon(move_icon))
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            font = item.font()
            font.setPointSizeF(10.5)
            item.setFont(font)
            table.setItem(row, col, item)

    def populate_move_table(self):
        self._ensure_move_table_rows()
        # SANs come from the reviews; only compute missing ones once.
        board = self.current_game.board() if self.current_game else chess.Board()
        sans = []
        for move in self.current_moves:
            sans.append(board.san(move))
            board.push(move)
        for move_index, san in enumerate(sans):
            review = (
                self.move_reviews[move_index]
                if move_index < len(self.move_reviews) else None
            )
            if review:
                self._set_move_table_item(review)
            else:
                row, col = move_index // 2, 1 + (move_index % 2)
                for table in (self.move_table,
                              getattr(self, "overview_move_table", None)):
                    if table is not None and row < table.rowCount():
                        item = QTableWidgetItem(san)
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        table.setItem(row, col, item)

    def handle_move_table_click(self, row, column):
        if column == 0:
            return
        position = row * 2 + (1 if column == 1 else 2)
        if position <= len(self.current_moves):
            self.go_to_position(position)
            self.analysis_views.setCurrentIndex(1)

    def open_summary_moment(self, item):
        position = item.data(Qt.ItemDataRole.UserRole)
        if position is not None:
            self.go_to_position(position)
            self.analysis_views.setCurrentIndex(1)

    def handle_full_analysis_result(self, result):
        self.position_analysis_results = result.get(
            "position_analyses", self.position_analysis_results)
        self.move_reviews = result.get("move_reviews", [])
        self.analysis_chart.set_data(result.get("evaluations", []))
        self.analysis_chart.set_current_index(self.current_position)
        if hasattr(self, "review_chart"):
            self.review_chart.set_data(result.get("evaluations", []))
            self.review_chart.set_current_index(self.current_position)
        counts = result.get("counts", {})
        self._report_state = "ready"
        self.update_summary_cards(counts, result)
        self.populate_move_table()
        total = max(1, result.get("total_moves", len(self.move_reviews)))
        quality = result.get("estimated_quality", 0)
        self.quality_score_label.setText(
            "{} / {}".format(self.num(quality), self.num(100)))
        # Key moment: a brilliant move if any, else the costliest error.
        reviews = [m for m in self.move_reviews if m]
        self._key_moment_review = next(
            (m for m in reviews
             if normalize_category(m.get("category")) == "brilliant"),
            None)
        if self._key_moment_review is None and reviews:
            errors = [m for m in reviews if normalize_category(
                m.get("category")) in ("blunder", "miss", "mistake")]
            if errors:
                self._key_moment_review = max(
                    errors, key=lambda m: m.get("wp_loss", 0))
        self.summary_progress.setValue(100)
        self._refresh_report_texts()
        self.full_analysis_status.setText(self.t(
            "analysis_complete_status",
            depth=self.num(result.get("depth", "—")),
            total=self.num(total)))
        self.summary_moments.clear()
        important = [m for m in reviews if normalize_category(
            m["category"]) in ("brilliant", "blunder", "mistake",
                                "miss", "inaccuracy")]
        if not important:
            self.summary_moments.addItem(self.t("no_critical_moment"))
        else:
            for move in important[:8]:
                item = QListWidgetItem(self.t(
                    "critical_moment_item",
                    number=self.num(move["move_number"]),
                    player=self.t(
                        "white" if move.get("player_color") == "white"
                        else "black"),
                    san=move["san"],
                    classification=classification_name(
                        move["category"], self.lang)))
                item.setData(Qt.ItemDataRole.UserRole,
                             move["position_index"])
                self.summary_moments.addItem(item)
        self.show_cached_position_analysis(self.current_position)

    def _set_cancel_enabled(self, enabled):
        for button in getattr(self, "cancel_analysis_buttons", []):
            button.setEnabled(bool(enabled))

    def cancel_analysis(self):
        """Cancel whichever analysis is running (full game or position)."""
        cancelled = False
        if self.full_analysis_worker is not None and self.full_analysis_worker.isRunning():
            self.full_analysis_worker.cancel()
            cancelled = True
        if self.analysis_worker is not None and self.analysis_worker.isRunning():
            self.analysis_worker.cancel()
            cancelled = True
        if cancelled:
            self._set_cancel_enabled(False)
            self.full_analysis_status.setText(self.t("cancelling"))
            self.analysis_status.setText(self.t("cancelling"))

    def handle_full_analysis_cancelled(self):
        self._report_state = "cancelled"
        self.full_analysis_status.setText(
            self.t("full_analysis_cancelled"))
        self._refresh_report_texts()
        self.summary_progress.setValue(0)

    def _running_workers(self):
        workers = []
        for worker in (self.worker, self.analysis_worker,
                       self.full_analysis_worker, self.pgn_load_worker):
            if worker is not None and worker.isRunning():
                workers.append(worker)
        return workers

    def closeEvent(self, event):
        workers = self._running_workers()
        if workers:
            # Stop everything first; only close once workers have really
            # finished so no QThread or Stockfish process is orphaned.
            self._closing = True
            self.pending_position_analysis = False
            for worker in workers:
                cancel = getattr(worker, "cancel", None)
                if callable(cancel):
                    cancel()
                else:
                    worker.requestInterruption()
            self.shared_engine.request_stop()
            self.full_analysis_status.setText(self.t("closing_app"))
            event.ignore()
            if not self._close_retry_scheduled:
                self._close_retry_scheduled = True
                QTimer.singleShot(300, self._retry_close)
            return
        self.shared_engine.close()
        event.accept()
        super().closeEvent(event)

    def _retry_close(self):
        self._close_retry_scheduled = False
        if self._running_workers():
            self._close_retry_scheduled = True
            QTimer.singleShot(300, self._retry_close)
            return
        self.close()

    def show_about(self):
        self.switch_page(5)  # About page in the sidebar

    def handle_full_analysis_error(self, error):
        self._report_state = "failed"
        self.full_analysis_status.setText(
            self.t("full_analysis_failed"))
        self._refresh_report_texts()
        self.report_subtitle.setText(str(error))
        QMessageBox.critical(
            self, self.t("game_analysis_error"), str(error))

    def full_analysis_finished(self):
        worker = self.full_analysis_worker
        self.full_analysis_worker = None
        self.full_analysis_button.setEnabled(self.current_game is not None)
        if worker is not None:
            worker.deleteLater()
        if not (
            self.analysis_worker is not None and self.analysis_worker.isRunning()
        ):
            self._set_cancel_enabled(False)

        if self.pending_position_analysis and not self._closing:
            self.analyze_current_position()

# ==================================================
# Run Application
# ==================================================


def _setup_logging():
    """Log errors with tracebacks to chess_analyzer.log next to the app."""
    log_dir = writable_dir()
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    log_path = log_dir / "chess_analyzer.log"
    handlers = [logging.StreamHandler()]
    try:
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    logger.info("Chess Analyzer starting; log file: %s", log_path)


def run_app():
    _setup_logging()
    app = QApplication(sys.argv)
    app.setOrganizationName("ChessAnalyzer")
    app.setApplicationName("ChessAnalyzer")
    app.setWindowIcon(app_icon())
    language = normalize_language(
        QSettings("ChessAnalyzer", "ChessAnalyzer").value(
            "language", "fa"))
    app.setLayoutDirection(
        Qt.LayoutDirection.RightToLeft if is_rtl(language)
        else Qt.LayoutDirection.LeftToRight)
    window = MainWindow()
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    run_app()

