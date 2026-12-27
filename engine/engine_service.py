"""Portable, resource-aware Stockfish service for Chess Analyzer."""

import logging
import os
import sys
import threading
from pathlib import Path

import chess
import chess.engine

from ui.i18n import tr

logger = logging.getLogger(__name__)


class AnalysisCancelled(Exception):
    """Raised when a running engine analysis is cancelled by the user."""


class EngineService:
    """Manage a local Stockfish process with portable resource defaults.

    Scores returned by ``analyze`` are always from White's point of view.
    Existing output keys are retained for compatibility with the UI.
    """

    # UI language for user-visible engine errors; set by the main window.
    lang = "fa"

    def __init__(self, engine_path=None, threads=None, hash_size=None,
                 resource_mode="auto", lang=None):
        if lang:
            type(self).lang = lang
        self.engine = None
        self.engine_path = (
            Path(engine_path).expanduser().resolve()
            if engine_path else self.find_stockfish()
        )
        self.hardware_info = self.detect_hardware()
        self.resource_mode = resource_mode or "auto"

        if self.resource_mode == "auto":
            defaults = self.recommended_resources(self.hardware_info)
            threads = defaults["threads"] if threads is None else threads
            hash_size = defaults["hash"] if hash_size is None else hash_size
        else:
            threads = 2 if threads is None else threads
            hash_size = 128 if hash_size is None else hash_size

        self.threads = max(1, int(threads))
        self.hash_size = max(16, int(hash_size))
        self._analyze_lock = threading.Lock()
        self._active_analysis = None
        self._stop_requested = threading.Event()
        self.start()

    # --------------------------------------------------
    # Hardware detection
    # --------------------------------------------------

    @staticmethod
    def _memory_total_bytes():
        """Return physical RAM in bytes without requiring psutil."""
        try:
            import psutil  # Optional dependency; never required.
            return int(psutil.virtual_memory().total)
        except Exception:
            pass

        if sys.platform.startswith("win"):
            try:
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                status = MEMORYSTATUSEX()
                status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                    return int(status.ullTotalPhys)
            except Exception:
                pass

        try:
            with open("/proc/meminfo", "r", encoding="ascii") as handle:
                for line in handle:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) * 1024
        except Exception:
            pass

        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return int(pages * page_size)
        except Exception:
            return 8 * 1024 ** 3

    @classmethod
    def _memory_available_bytes(cls):
        """Return currently available physical RAM, with portable fallbacks."""
        try:
            import psutil
            return int(psutil.virtual_memory().available)
        except Exception:
            pass

        if sys.platform.startswith("win"):
            try:
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                status = MEMORYSTATUSEX()
                status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                    return int(status.ullAvailPhys)
            except Exception:
                pass

        try:
            with open("/proc/meminfo", "r", encoding="ascii") as handle:
                for line in handle:
                    if line.startswith("MemAvailable:"):
                        return int(line.split()[1]) * 1024
        except Exception:
            pass

        return max(512 * 1024 ** 2, cls._memory_total_bytes() // 2)

    @classmethod
    def detect_hardware(cls):
        logical = max(1, int(os.cpu_count() or 1))
        physical = None
        try:
            import psutil
            physical = psutil.cpu_count(logical=False)
        except Exception:
            pass
        if not physical and sys.platform.startswith("linux"):
            # Count unique (physical id, core id) pairs from /proc/cpuinfo.
            try:
                cores = set()
                phys = core = None
                with open("/proc/cpuinfo", "r", encoding="ascii",
                          errors="ignore") as handle:
                    for line in handle:
                        if line.startswith("physical id"):
                            phys = line.split(":", 1)[1].strip()
                        elif line.startswith("core id"):
                            core = line.split(":", 1)[1].strip()
                        elif not line.strip() and phys is not None:
                            cores.add((phys, core))
                            phys = core = None
                if phys is not None:
                    cores.add((phys, core))
                if cores:
                    physical = len(cores)
            except Exception:
                physical = None
        if not physical:
            # Conservative fallback: assume hyper-threading.
            physical = max(1, (logical + 1) // 2)

        ram_bytes = cls._memory_total_bytes()
        available_bytes = cls._memory_available_bytes()
        return {
            "logical_cores": logical,
            "physical_cores": max(1, int(physical)),
            "ram_bytes": int(ram_bytes),
            "ram_gb": round(ram_bytes / (1024 ** 3), 1),
            "ram_available_bytes": int(available_bytes),
            "ram_available_gb": round(available_bytes / (1024 ** 3), 1),
            "platform": sys.platform,
        }

    @staticmethod
    def recommended_resources(hardware_info=None):
        """Threads/Hash for fixed-depth analysis.

        Depth is locked (15/21), so more search threads and a larger hash
        only make the same-depth search finish sooner; they do not change
        the requested depth or trade quality for speed.  Stockfish still
        benefits from hyper-threads at fixed depth, so threads are based
        on logical CPUs with headroom left for the OS/UI, capped at 8
        (beyond that, fixed-depth gains flatten out on desktop CPUs).
        Hash sizing is unchanged from the delivered version: a
        2026-12-26 benchmark showed larger hash shifted fixed-depth
        classifications near thresholds, and Mahdi's rule is that
        analysis quality/behaviour must not change for speed.
        """
        info = hardware_info or EngineService.detect_hardware()
        physical = max(1, int(info.get("physical_cores", 1)))
        ram_gb = float(info.get("ram_available_gb", info.get("ram_gb", 4)))

        threads = max(1, physical - 1) if physical > 2 else 1
        threads = min(8, threads)

        if ram_gb <= 4:
            hash_mb = 64
        elif ram_gb <= 8:
            hash_mb = 128
        elif ram_gb <= 16:
            hash_mb = 256
        else:
            hash_mb = 512

        return {"threads": threads, "hash": hash_mb}

    @staticmethod
    def cache_namespace(engine_path=None):
        """Fingerprint of the Stockfish binary for cache invalidation.

        Cached results are namespaced by binary name + size + mtime, so
        replacing or upgrading Stockfish never serves stale evaluations
        from the old engine.  Returns a stable fallback when the binary
        cannot be found (the disk cache then simply starts empty).
        """
        try:
            path = (Path(engine_path).expanduser().resolve()
                    if engine_path else EngineService.find_stockfish())
            stat = path.stat()
            return "{}:{}:{}".format(path.name, stat.st_size, stat.st_mtime_ns)
        except Exception:
            return "stockfish-unknown"

    # --------------------------------------------------
    # Find Stockfish
    # --------------------------------------------------

    @classmethod
    def find_stockfish(cls, lang=None):
        lang = lang or cls.lang
        project_dir = Path(__file__).resolve().parent.parent
        stockfish_dir = project_dir / "engine" / "stockfish"
        if not stockfish_dir.exists():
            raise FileNotFoundError(
                tr("err_stockfish_dir", lang, path=stockfish_dir)
            )

        candidates = []
        # Prefer a binary placed directly in engine/stockfish (fast path);
        # only walk the whole tree (which may contain the C++ sources)
        # when nothing suitable is found there.
        def _is_binary(path):
            if not path.is_file() or "stockfish" not in path.name.lower():
                return False
            if os.name == "nt":
                return path.suffix.lower() == ".exe"
            return path.suffix.lower() != ".exe" and os.access(str(path), os.X_OK)

        direct = [path for path in stockfish_dir.iterdir() if path.is_file()]
        paths = direct if any(_is_binary(path) for path in direct) \
            else list(stockfish_dir.rglob("*"))
        for path in paths:
            if not path.is_file() or "stockfish" not in path.name.lower():
                continue
            if os.name == "nt":
                if path.suffix.lower() != ".exe":
                    continue
            else:
                if path.suffix.lower() == ".exe":
                    continue
                if not os.access(str(path), os.X_OK):
                    continue
            candidates.append(path)

        if not candidates:
            expected = "stockfish*.exe" if os.name == "nt" else "executable Stockfish binary"
            raise FileNotFoundError(
                tr("err_stockfish_missing", lang, expected=expected)
            )

        candidates.sort(key=lambda path: (
            0 if path.name.lower() in ("stockfish.exe", "stockfish") else 1,
            len(str(path)),
            str(path).lower(),
        ))
        return candidates[0].resolve()

    # --------------------------------------------------
    # Start / configure
    # --------------------------------------------------

    def start(self):
        if self.engine is not None:
            return
        if not self.engine_path.exists():
            raise FileNotFoundError(
                tr("err_stockfish_file", type(self).lang, path=self.engine_path)
            )

        try:
            self.engine = chess.engine.SimpleEngine.popen_uci(str(self.engine_path))
            options = self.engine.options
            configuration = {}

            if "Threads" in options:
                option = options["Threads"]
                value = self.threads
                if option.min is not None:
                    value = max(option.min, value)
                if option.max is not None:
                    value = min(option.max, value)
                configuration["Threads"] = value
                self.threads = value

            if "Hash" in options:
                option = options["Hash"]
                value = self.hash_size
                if option.min is not None:
                    value = max(option.min, value)
                if option.max is not None:
                    value = min(option.max, value)
                configuration["Hash"] = value
                self.hash_size = value

            if configuration:
                self.engine.configure(configuration)
        except Exception as error:
            logger.exception("Stockfish failed to start: %s", self.engine_path)
            failed_engine = self.engine
            self.engine = None
            if failed_engine is not None:
                try:
                    failed_engine.close()
                except Exception:
                    logger.exception("Closing the failed Stockfish process failed")
            raise RuntimeError(tr("err_stockfish_start", type(self).lang, error=error)) from error

    # --------------------------------------------------
    # Analyze
    # --------------------------------------------------

    def request_stop(self):
        """Ask a running analysis to stop. Safe to call from any thread."""
        self._stop_requested.set()
        analysis = self._active_analysis
        if analysis is not None:
            try:
                analysis.stop()
            except Exception:
                logger.exception("Stopping the running Stockfish analysis failed")

    @staticmethod
    def _terminal_result(board):
        """Direct result for finished positions; no engine call needed."""
        if board.is_checkmate():
            # Side to move is mated.  Keep the sign in "score" because
            # mate == 0 alone does not say which colour was mated.
            white_mated = board.turn == chess.WHITE
            return [{
                "score": -100000 if white_mated else 100000,
                "mate": 0,
                "best_move": None,
                "best_move_uci": None,
                "pv": [],
                "depth": 0,
                "score_is_mate": True,
                "score_text": "M-0" if white_mated else "M+0",
                "nodes": None,
                "nps": None,
                "time": None,
            }]
        if board.is_stalemate() or board.is_insufficient_material() \
                or board.is_seventyfive_moves() or board.is_fivefold_repetition():
            return [{
                "score": 0,
                "mate": None,
                "best_move": None,
                "best_move_uci": None,
                "pv": [],
                "depth": 0,
                "score_is_mate": False,
                "score_text": "+0.00",
                "nodes": None,
                "nps": None,
                "time": None,
            }]
        return None

    def analyze(self, board, depth=15, multipv=1, time_limit=None):
        if not isinstance(board, chess.Board):
            raise TypeError(tr("err_board_type", type(self).lang))

        terminal = self._terminal_result(board)
        if terminal is not None:
            return terminal[:max(1, int(multipv))]

        # One shared engine may be used by the full-game worker and the
        # single-position worker; serialise access to the process.
        with self._analyze_lock:
            return self._analyze_locked(board, depth, multipv, time_limit)

    def _analyze_locked(self, board, depth, multipv, time_limit):
        if self.engine is None:
            self.start()
        if self.engine is None:
            raise RuntimeError(tr("err_engine_inactive", type(self).lang))

        multipv = max(1, min(int(multipv), 5))
        if time_limit is not None:
            limit = chess.engine.Limit(
                time=max(0.05, float(time_limit)),
                depth=max(1, int(depth)),
            )
        else:
            limit = chess.engine.Limit(depth=max(1, int(depth)))

        self._stop_requested.clear()
        try:
            with self.engine.analysis(board, limit, multipv=multipv) as analysis:
                self._active_analysis = analysis
                try:
                    for _info in analysis:
                        if self._stop_requested.is_set():
                            analysis.stop()
                            break
                finally:
                    self._active_analysis = None
                if self._stop_requested.is_set():
                    raise AnalysisCancelled()
                raw_results = analysis.multipv

            output = []
            for result in raw_results:
                pov_score = result.get("score")
                if pov_score is None:
                    logger.error("Stockfish returned a line without a score: %r", result)
                    raise RuntimeError(tr("err_no_score", type(self).lang))
                white_score = pov_score.white()
                centipawns = white_score.score(mate_score=100000)
                mate = white_score.mate()

                pv = result.get("pv") or []
                san_moves = []
                temp_board = board.copy(stack=False)
                for move in pv[:20]:
                    if move not in temp_board.legal_moves:
                        break
                    san_moves.append(temp_board.san(move))
                    temp_board.push(move)

                first_move = pv[0] if pv else None
                if first_move is not None and first_move in board.legal_moves:
                    best_move = board.san(first_move)
                    best_move_uci = first_move.uci()
                else:
                    best_move = None
                    best_move_uci = None

                if mate is not None:
                    if mate == 0:
                        score_text = "M+0" if centipawns > 0 else "M-0"
                    else:
                        score_text = "M{:+d}".format(mate)
                else:
                    score_text = "{:+.2f}".format(centipawns / 100.0)

                output.append({
                    "score": int(centipawns),
                    "mate": mate,
                    "best_move": best_move,
                    "best_move_uci": best_move_uci,
                    "pv": san_moves,
                    "depth": int(result.get("depth", 0) or 0),
                    "score_is_mate": mate is not None,
                    "score_text": score_text,
                    "nodes": result.get("nodes"),
                    "nps": result.get("nps"),
                    "time": result.get("time"),
                })
            if not output:
                raise RuntimeError(tr("err_no_result", type(self).lang))
            return output

        except AnalysisCancelled:
            raise
        except chess.engine.EngineTerminatedError as error:
            logger.exception("Stockfish process terminated during analysis")
            self.engine = None
            raise RuntimeError(
                tr("err_engine_terminated", type(self).lang)
            ) from error
        except RuntimeError:
            raise
        except Exception as error:
            logger.exception("Stockfish analysis failed")
            raise RuntimeError(tr("err_analysis_failed", type(self).lang, error=error)) from error
        finally:
            self._active_analysis = None

    def close(self):
        self.request_stop()
        engine = self.engine
        self.engine = None
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                logger.exception("Stockfish quit failed; closing transport")
                try:
                    engine.close()
                except Exception:
                    logger.exception("Stockfish close failed")


class SharedEngine:
    """Owns one reusable EngineService shared by all analysis workers.

    The engine is created lazily inside whichever worker thread needs it
    first, reused across games and single-position analyses (keeping its
    hash warm), and closed once when the application exits.
    """

    def __init__(self):
        self._service = None
        self._lock = threading.Lock()

    def get(self):
        with self._lock:
            if self._service is None:
                self._service = EngineService()
            return self._service

    @property
    def service(self):
        return self._service

    def request_stop(self):
        service = self._service
        if service is not None:
            service.request_stop()

    def close(self):
        with self._lock:
            service = self._service
            self._service = None
        if service is not None:
            service.close()

    def __enter__(self):
        if self.engine is None:
            self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
