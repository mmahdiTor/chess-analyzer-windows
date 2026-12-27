"""Persian/English translations for Chess Analyzer (GUI-free, testable).

Every user-visible string lives here as ``key -> {"fa": ..., "en": ...}``.
Use :func:`tr` to look a string up; ``{name}`` placeholders are filled from
keyword arguments.  Classification names and move explanations are localized
here too, so the analysis pipeline stays language-neutral.
"""

LANGUAGES = ("fa", "en")
DEFAULT_LANGUAGE = "fa"

_FA_DIGITS = str.maketrans("0123456789%", "۰۱۲۳۴۵۶۷۸۹٪")


def normalize_language(language):
    return language if language in LANGUAGES else DEFAULT_LANGUAGE


def is_rtl(language):
    return normalize_language(language) == "fa"


def localize_number(value, language):
    """Persian digits/percent sign for fa; plain text for en."""
    text = str(value)
    if normalize_language(language) == "fa":
        return text.translate(_FA_DIGITS)
    return text


def tr(key, language=DEFAULT_LANGUAGE, **kwargs):
    entry = TRANSLATIONS[key]
    text = entry[normalize_language(language)]
    if kwargs:
        text = text.format(**kwargs)
    return text


# Short classification names (report cards, move list, review banner).
CLASSIFICATION_NAMES = {
    "brilliant": {"fa": "درخشان", "en": "Brilliant"},
    "great": {"fa": "عالی", "en": "Great"},
    "best": {"fa": "بهترین", "en": "Best"},
    "excellent": {"fa": "بسیار خوب", "en": "Excellent"},
    "good": {"fa": "خوب", "en": "Good"},
    "book": {"fa": "کتابی", "en": "Book"},
    "inaccuracy": {"fa": "نادقیق", "en": "Inaccuracy"},
    "mistake": {"fa": "اشتباه", "en": "Mistake"},
    "miss": {"fa": "از دست دادن برد", "en": "Miss"},
    "blunder": {"fa": "اشتباه فاحش", "en": "Blunder"},
}

# Chess annotation suffixes shown after the English banner label
# (the Persian banner in the approved mockup has no suffix).
CLASSIFICATION_SUFFIX = {
    "brilliant": "!!", "great": "!", "best": "", "excellent": "",
    "good": "", "book": "", "inaccuracy": "?!", "mistake": "?",
    "miss": "", "blunder": "??",
}


def classification_name(category, language=DEFAULT_LANGUAGE):
    category = str(category or "").lower()
    if category == "missed_win":
        category = "miss"
    entry = CLASSIFICATION_NAMES.get(category)
    if entry is None:
        return str(category)
    return entry[normalize_language(language)]


def classification_banner(category, language=DEFAULT_LANGUAGE):
    name = classification_name(category, language)
    if normalize_language(language) == "en":
        suffix = CLASSIFICATION_SUFFIX.get(str(category or "").lower(), "")
        if suffix:
            return "{} {}".format(name, suffix)
    return name


def explanation_text(category, language=DEFAULT_LANGUAGE, *, san="",
                     best_move="", wp_loss=0.0, before_wp=50.0,
                     after_wp=50.0, sacrifice=0):
    """Localized version of analysis_logic.explanation_fa."""
    category = str(category or "").lower()
    if category == "missed_win":
        category = "miss"
    lang = normalize_language(language)
    if lang == "fa":
        from ui.analysis_logic import explanation_fa
        return explanation_fa(
            category, san=san, best_move=best_move, wp_loss=wp_loss,
            before_wp=before_wp, after_wp=after_wp, sacrifice=sacrifice,
        )
    best_text = " The engine's best move was {}.".format(best_move) if best_move else ""
    if category == "book":
        return "This move is still in known opening theory and counts as a book move."
    if category == "brilliant":
        return ("A successful tactical sacrifice: a piece worth about {} "
                "centipawns was left en prise, yet the position stayed good."
                ).format(int(sacrifice))
    if category == "great":
        return ("Almost the only good move in this position; the alternatives "
                "would have made things noticeably worse.")
    if category == "best":
        return "Exactly the move the engine recommends as best."
    if category == "miss":
        return ("The win chance went from about {:.0f}% to {:.0f}% and the "
                "winning opportunity was missed.{}"
                ).format(before_wp, after_wp, best_text)
    if category in ("excellent", "good"):
        return ("A sound move; the win chance dropped by only about {:.1f} "
                "percentage points.{}").format(wp_loss, best_text)
    if category == "inaccuracy":
        return ("Slightly inaccurate; the win chance dropped by about {:.1f} "
                "percentage points.{}").format(wp_loss, best_text)
    if category == "mistake":
        return ("An important mistake; the win chance went from about {:.0f}% "
                "to {:.0f}%.{}").format(before_wp, after_wp, best_text)
    if category == "blunder":
        return ("A blunder; the win chance collapsed from about {:.0f}% to "
                "{:.0f}%.{}").format(before_wp, after_wp, best_text)
    return "This move was classified from the change in win probability."


TRANSLATIONS = {
    # --- App / sidebar ---
    "app_subtitle": {"fa": "تحلیل حرفه‌ای بازی", "en": "Pro game analysis"},
    "nav_home": {"fa": "خانه", "en": "Home"},
    "nav_games": {"fa": "بازی‌ها", "en": "Games"},
    "nav_history": {"fa": "تاریخچه", "en": "History"},
    "nav_stats": {"fa": "آمار", "en": "Stats"},
    "nav_settings": {"fa": "تنظیمات", "en": "Settings"},
    "nav_about": {"fa": "درباره ما", "en": "About"},
    "error": {"fa": "خطا", "en": "Error"},
    "success": {"fa": "موفق", "en": "Success"},
    "result": {"fa": "نتیجه", "en": "Result"},
    "white": {"fa": "سفید", "en": "White"},
    "black": {"fa": "سیاه", "en": "Black"},
    "white_player": {"fa": "بازیکن سفید", "en": "White player"},
    "black_player": {"fa": "بازیکن سیاه", "en": "Black player"},
    "rating": {"fa": "ریتینگ {elo}", "en": "Rating {elo}"},
    "rating_unknown": {"fa": "ریتینگ نامشخص", "en": "Rating unknown"},
    "rating_not_recorded": {"fa": "ریتینگ ثبت نشده", "en": "No rating recorded"},
    "won_game": {"fa": "برنده بازی", "en": "Won"},
    "lost_game": {"fa": "بازنده بازی", "en": "Lost"},
    "draw": {"fa": "مساوی", "en": "Draw"},
    "game_in_progress": {"fa": "بازی در جریان", "en": "In progress"},
    "waiting_game": {"fa": "در انتظار بازی", "en": "Waiting for a game"},
    "versus": {"fa": "مقابل", "en": "vs"},
    "result_label": {"fa": "نتیجه: {result}", "en": "Result: {result}"},

    # --- Dashboard / Home ---
    "greeting": {"fa": "سلام {name}", "en": "Hello {name}"},
    "greeting_default_name": {"fa": "شطرنج‌باز", "en": "there"},
    "home_subtitle": {"fa": "بازی‌های تو آماده تحلیل‌اند",
                      "en": "Your games are ready to analyze"},
    "new_analysis": {"fa": "تحلیل بازی جدید", "en": "Analyze a new game"},
    "connect_account": {"fa": "اتصال حساب", "en": "Connect account"},
    "username_placeholder": {"fa": "نام کاربری", "en": "Username"},
    "username_placeholder_full": {"fa": "نام کاربری Chess.com",
                                  "en": "Chess.com username"},
    "download_games": {"fa": "دانلود بازی‌ها", "en": "Download games"},
    "fetch_archives": {"fa": "دریافت آرشیو ماه‌ها", "en": "Fetch monthly archives"},
    "download_month": {"fa": "دانلود ماه انتخاب‌شده",
                       "en": "Download selected month"},
    "select_month": {"fa": "انتخاب ماه:", "en": "Select month:"},
    "fetch_archives_first": {"fa": "ابتدا آرشیوها را دریافت کنید",
                             "en": "Fetch the archives first"},
    "fetching_archives": {"fa": "در حال دریافت آرشیوها...",
                          "en": "Fetching archives..."},
    "no_archive_found": {"fa": "آرشیوی پیدا نشد", "en": "No archive found"},
    "ready_download": {"fa": "آماده دریافت بازی‌ها",
                       "en": "Ready to download games"},
    "connecting_chesscom": {"fa": "در حال ارتباط با Chess.com، لطفاً صبر کنید...",
                            "en": "Connecting to Chess.com, please wait..."},
    "player_not_connected": {"fa": "حسابی متصل نیست",
                             "en": "No account connected"},
    "player_connect_hint": {
        "fa": "نام کاربری Chess.com را وارد کن تا بازی‌هایت دانلود شود",
        "en": "Enter your Chess.com username to download your games"},
    "player_connected": {"fa": "حساب متصل است", "en": "Account connected"},
    "games_downloaded": {"fa": "{count} بازی دانلود شده",
                         "en": "{count} games downloaded"},
    "recent_games": {"fa": "بازی‌های اخیر", "en": "Recent games"},
    "view_all": {"fa": "مشاهده همه", "en": "View all"},
    "col_opponent": {"fa": "حریف", "en": "Opponent"},
    "col_game_type": {"fa": "نوع بازی", "en": "Game type"},
    "col_result": {"fa": "نتیجه", "en": "Result"},
    "col_your_accuracy": {"fa": "دقت تو", "en": "Your accuracy"},
    "col_date": {"fa": "تاریخ", "en": "Date"},
    "col_white": {"fa": "بازیکن سفید", "en": "White"},
    "col_black": {"fa": "بازیکن سیاه", "en": "Black"},
    "no_games_yet": {
        "fa": "هنوز بازی‌ای بارگذاری نشده است. حساب Chess.com را متصل کن یا فایل PGN انتخاب کن.",
        "en": "No games loaded yet. Connect your Chess.com account or open a PGN file."},
    "win": {"fa": "برد", "en": "Win"},
    "minutes": {"fa": "{n} دقیقه", "en": "{n} min"},
    "minutes_increment": {"fa": "{n}+{inc} دقیقه", "en": "{n}+{inc} min"},
    "loss": {"fa": "باخت", "en": "Loss"},

    # --- Games / history / stats pages ---
    "games_title": {"fa": "بازی‌های من", "en": "My games"},
    "games_subtitle": {
        "fa": "یک بازی را انتخاب کن تا گزارش و بررسی حرکت‌به‌حرکت آن را ببینی.",
        "en": "Pick a game to see its report and move-by-move review."},
    "import_pgn": {"fa": "＋  انتخاب فایل PGN", "en": "+  Open PGN file"},
    "analyze_selected": {"fa": "تحلیل بازی انتخاب‌شده",
                         "en": "Analyze selected game"},
    "history_title": {"fa": "تاریخچه", "en": "History"},
    "history_subtitle": {
        "fa": "بازی‌های بارگذاری‌شده در این نشست؛ برای تحلیل روی یک بازی دابل‌کلیک کن.",
        "en": "Games loaded in this session; double-click a game to analyze it."},
    "history_empty": {
        "fa": "هنوز بازی‌ای در تاریخچه نیست. از صفحه خانه بازی دانلود کن یا فایل PGN باز کن.",
        "en": "No games in history yet. Download games from Home or open a PGN file."},
    "stats_title": {"fa": "آمار", "en": "Stats"},
    "stats_subtitle": {
        "fa": "آمار آخرین بازی تحلیل‌شده",
        "en": "Statistics of the most recently analyzed game"},
    "stats_empty": {
        "fa": "هنوز بازی‌ای تحلیل نشده است. یک بازی را تحلیل کن تا آمارش اینجا نمایش داده شود.",
        "en": "No game analyzed yet. Analyze a game and its stats will appear here."},
    "stats_games_loaded": {"fa": "بازی‌های بارگذاری‌شده: {count}",
                           "en": "Games loaded: {count}"},
    "overall_accuracy": {"fa": "دقت کلی", "en": "Overall accuracy"},

    # --- Report page ---
    "review_game": {"fa": "بررسی بازی", "en": "Game Review"},
    "select_game_first": {"fa": "ابتدا یک بازی را انتخاب کن.",
                          "en": "Select a game first."},
    "analysis_auto_starts": {
        "fa": "با انتخاب بازی، تحلیل خودکار آغاز می‌شود.",
        "en": "Analysis starts automatically when you pick a game."},
    "cancel_analysis": {"fa": "لغو تحلیل", "en": "Cancel"},
    "flip_to_black": {"fa": "تغییر دید سیاه", "en": "View as Black"},
    "flip_to_white": {"fa": "تغییر دید سفید", "en": "View as White"},
    "report_ready": {"fa": "گزارش بازی آماده است", "en": "Game report is ready"},
    "report_analyzing": {"fa": "در حال بررسی بازی", "en": "Analyzing the game"},
    "report_ready_to_analyze": {"fa": "بازی آماده تحلیل است",
                                "en": "Game is ready to analyze"},
    "report_subtitle_auto": {
        "fa": "تحلیل خودکار: ابتدا تمام موقعیت‌ها با عمق ۱۵، سپس موقعیت‌های حساس با عمق بالاتر.",
        "en": "Automatic analysis: every position at depth 15 first, then key positions deeper."},
    "report_subtitle_depths": {
        "fa": "ابتدا تمام موقعیت‌ها با عمق ۱۵ بررسی می‌شوند؛ سپس فقط موقعیت‌های حساس با عمق بالاتر دوباره تحلیل خواهند شد.",
        "en": "Every position is checked at depth 15 first; then only key positions are re-analyzed deeper."},
    "report_subtitle_result": {
        "fa": "نتایج تحلیل Stockfish پس از بررسی بازی نمایش داده می‌شود.",
        "en": "Stockfish results appear here after the game is analyzed."},
    "report_summary": {
        "fa": "{total} نیم‌حرکت بررسی شد؛ {blunders} بلاندر، {mistakes} اشتباه و {brilliants} حرکت درخشان شناسایی شد.",
        "en": "{total} half-moves reviewed; {blunders} blunders, {mistakes} mistakes and {brilliants} brilliant moves found."},
    "white_accuracy": {"fa": "دقت سفید", "en": "White accuracy"},
    "black_accuracy": {"fa": "دقت سیاه", "en": "Black accuracy"},
    "eval_trend": {"fa": "روند ارزیابی بازی", "en": "Evaluation trend"},
    "key_moment": {"fa": "لحظه کلیدی", "en": "Key moment"},
    "key_moment_title": {"fa": "لحظه کلیدی: حرکت {number} {player}",
                         "en": "Key moment: move {number} by {player}"},
    "key_moment_empty": {
        "fa": "پس از تحلیل، مهم‌ترین لحظه بازی اینجا نمایش داده می‌شود.",
        "en": "After analysis, the key moment of the game appears here."},
    "key_moment_none": {
        "fa": "تحلیل کامل شد؛ لحظه کلیدی مشخصی با آستانه‌های فعلی پیدا نشد.",
        "en": "Analysis complete; no clear key moment found with the current thresholds."},
    "best_move_summary": {"fa": "بهترین حرکت: {best} · حرکت بازی‌شده: {san}",
                          "en": "Best move: {best} · Played move: {san}"},
    "estimated_accuracy": {"fa": "دقت تخمینی بازی", "en": "Estimated game accuracy"},
    "review_moves_cta": {"fa": "بررسی حرکت‌به‌حرکت", "en": "Review move by move"},
    "chart_empty": {"fa": "نمودار پس از تحلیل بازی نمایش داده می‌شود.",
                    "en": "The chart appears after the game is analyzed."},
    "chart_tooltip": {"fa": "برای رفتن به آن موقعیت روی نمودار کلیک کنید",
                      "en": "Click the chart to jump to that position"},
    "chart_start": {"fa": "شروع بازی", "en": "Start"},
    "chart_end": {"fa": "پایان بازی", "en": "End"},
    "eval_bar_tooltip": {
        "fa": "برآورد شانس برتری سفید و سیاه بر اساس ارزیابی Stockfish",
        "en": "Estimated White/Black advantage from the Stockfish evaluation"},

    # --- Review page ---
    "back_to_report": {"fa": "→  بازگشت به گزارش", "en": "←  Back to report"},
    "review_title": {"fa": "بررسی حرکت‌به‌حرکت", "en": "Move-by-Move Review"},
    "review_accuracy": {"fa": "دقت سفید {white} - دقت سیاه {black}",
                        "en": "White accuracy: {white} - Black accuracy: {black}"},
    "waiting_analysis": {"fa": "در انتظار تحلیل", "en": "Waiting for analysis"},
    "played_move": {"fa": "حرکت انجام‌شده:", "en": "Played move:"},
    "evaluation": {"fa": "ارزیابی:", "en": "Evaluation:"},
    "best_move": {"fa": "بهترین حرکت:", "en": "Best move:"},
    "best_branch_eval": {"fa": "ارزیابی بهترین شاخه:", "en": "Best branch eval:"},
    "engine_branch": {"fa": "شاخه بهتر موتور:", "en": "Engine best branch:"},
    "eval_loss": {"fa": "افت ارزیابی: {loss} پیاده",
                  "en": "Evaluation loss: {loss} pawns"},
    "eval_loss_empty": {"fa": "افت ارزیابی: —", "en": "Evaluation loss: —"},
    "game_moves": {"fa": "حرکت‌های بازی", "en": "Game moves"},
    "col_number": {"fa": "شماره", "en": "#"},
    "col_white_short": {"fa": "سفید", "en": "White"},
    "col_black_short": {"fa": "سیاه", "en": "Black"},
    "nav_first": {"fa": "ابتدای بازی", "en": "First position"},
    "nav_prev": {"fa": "حرکت قبلی", "en": "Previous move"},
    "nav_next": {"fa": "حرکت بعدی", "en": "Next move"},
    "nav_last": {"fa": "انتهای بازی", "en": "Last position"},
    "start_position": {"fa": "شروع بازی", "en": "Starting position"},
    "move_position": {"fa": "حرکت {number} - حرکت {player}",
                      "en": "Move {number} - {player}"},
    "position_label_start": {"fa": "حرکت: شروع بازی", "en": "Move: start"},
    "analysis_ready_position": {"fa": "تحلیل آماده است | موقعیت {position}",
                                "en": "Analysis ready | position {position}"},
    "position_queued": {"fa": "این موقعیت هنوز در صف تحلیل است...",
                        "en": "This position is still queued for analysis..."},
    "no_analysis_position": {"fa": "تحلیلی برای این موقعیت ثبت نشده است.",
                             "en": "No analysis recorded for this position."},
    "ready_analysis": {"fa": "آماده تحلیل", "en": "Ready to analyze"},
    "user_branch": {"fa": "شاخه کاربر", "en": "Your branch"},
    "branch_label": {"fa": "شاخه تحلیل: {sans}", "en": "Analysis branch: {sans}"},
    "branch_move": {"fa": "حرکت شاخه: {san}", "en": "Branch move: {san}"},
    "branch_moves": {"fa": "حرکت‌های شاخه: {sans}", "en": "Branch moves: {sans}"},
    "branch_game_over": {"fa": "بازی در این شاخه به پایان رسیده است.",
                         "en": "The game is over in this branch."},
    "engine_analyzing_branch": {"fa": "Stockfish در حال تحلیل این موقعیت است…",
                                "en": "Stockfish is analyzing this position…"},
    "analyzing_branch": {"fa": "در حال تحلیل موقعیت شاخه جدید...",
                         "en": "Analyzing the new branch position..."},
    "best_continuation": {"fa": "بهترین ادامه: {move}",
                          "en": "Best continuation: {move}"},
    "best_suggested": {"fa": "بهترین حرکت پیشنهادی: {move}",
                       "en": "Suggested best move: {move}"},
    "no_move_yet": {"fa": "هنوز حرکتی انجام نشده است.",
                    "en": "No move has been played yet."},
    "promotion_title": {"fa": "ترفیع پیاده", "en": "Pawn promotion"},
    "promotion_prompt": {"fa": "مهره ترفیع را انتخاب کنید:",
                         "en": "Choose the promotion piece:"},
    "piece_queen": {"fa": "وزیر", "en": "Queen"},
    "piece_rook": {"fa": "رخ", "en": "Rook"},
    "piece_bishop": {"fa": "فیل", "en": "Bishop"},
    "piece_knight": {"fa": "اسب", "en": "Knight"},
    "variation_lines_title": {"fa": "خط‌های پیشنهادی Stockfish",
                              "en": "Stockfish suggested lines"},
    "variation_tooltip": {
        "fa": "کلیک: نمایش فلش حرکت اول لاین — دابل‌کلیک: بازی کردن آن حرکت روی صفحه",
        "en": "Click: show the line's first move arrow — double-click: play it on the board"},
    "variation_back": {"fa": "برگشت در شاخه", "en": "Step back in branch"},
    "return_mainline": {"fa": "بازگشت به خط اصلی", "en": "Return to main line"},
    "no_engine_line": {"fa": "هنوز خطی از موتور دریافت نشده است.",
                       "en": "No engine line received yet."},
    "next_suggested_line": {"fa": "خط پیشنهادی بعدی:\n—",
                            "en": "Next suggested line:\n—"},
    "reanalyze_game": {"fa": "تحلیل مجدد", "en": "Re-analyze"},
    "depth_label": {"fa": "عمق تحلیل تک‌موقعیت (جدا از تحلیل کامل بازی)",
                    "en": "Single-position depth (separate from full-game analysis)"},
    "depth_fast": {"fa": "{depth} · سریع", "en": "{depth} · fast"},
    "depth_balanced": {"fa": "{depth} · متعادل", "en": "{depth} · balanced"},
    "depth_precise": {"fa": "{depth} · دقیق", "en": "{depth} · precise"},
    "depth_deep": {"fa": "{depth} · عمیق", "en": "{depth} · deep"},
    "depth_very_deep": {"fa": "عمق {depth} · بسیار عمیق",
                        "en": "Depth {depth} · very deep"},
    "analyze_position": {"fa": "تحلیل موقعیت", "en": "Analyze"},
    "engine_analyzing": {"fa": "Stockfish در حال تحلیل موقعیت است...",
                         "en": "Stockfish is analyzing the position..."},
    "engine_no_result": {"fa": "موتور نتیجه‌ای برنگرداند.",
                         "en": "The engine returned no result."},
    "mate_white": {"fa": "مات به نفع سفید در {mate} حرکت",
                   "en": "Mate for White in {mate}"},
    "mate_black": {"fa": "مات به نفع سیاه در {mate} حرکت",
                   "en": "Mate for Black in {mate}"},
    "mate_position": {"fa": "موقعیت مات", "en": "Checkmate"},
    "unknown": {"fa": "نامشخص", "en": "Unknown"},
    "analysis_failed": {"fa": "تحلیل با خطا مواجه شد.", "en": "Analysis failed."},
    "stockfish_error": {"fa": "خطای Stockfish", "en": "Stockfish error"},
    "analysis_cancelled": {"fa": "تحلیل لغو شد.", "en": "Analysis cancelled."},
    "cancelling": {"fa": "در حال لغو تحلیل…", "en": "Cancelling analysis…"},
    "full_analysis_cancelled": {"fa": "تحلیل بازی لغو شد.",
                                "en": "Game analysis cancelled."},
    "analysis_cancelled_title": {"fa": "تحلیل لغو شد", "en": "Analysis cancelled"},
    "analysis_cancelled_hint": {
        "fa": "می‌توانید هر وقت خواستید با دکمه «تحلیل مجدد بازی» دوباره شروع کنید.",
        "en": "You can start again any time with the Re-analyze game button."},
    "full_analysis_failed": {"fa": "تحلیل کامل بازی با خطا مواجه شد.",
                             "en": "Full-game analysis failed."},
    "analysis_incomplete": {"fa": "تحلیل کامل نشد", "en": "Analysis incomplete"},
    "game_analysis_error": {"fa": "خطای تحلیل بازی", "en": "Game analysis error"},
    "analysis_complete_status": {
        "fa": "تحلیل کامل شد  •  عمق {depth}  •  {total} نیم‌حرکت",
        "en": "Analysis complete  •  depth {depth}  •  {total} half-moves"},
    "ready_auto_depth": {"fa": "آماده تحلیل خودکار با عمق ۱۵",
                         "en": "Ready for automatic depth-15 analysis"},
    "phase_scan_start": {"fa": "مرحله ۱: بررسی تمام موقعیت‌ها با عمق ۱۵… 0٪",
                         "en": "Stage 1: checking every position at depth 15… 0%"},
    "phase1": {
        "fa": "مرحله ۱ از ۴: اسکن موقعیت‌ها با عمق {depth} — موقعیت {position} از {total} ({percent}٪)",
        "en": "Stage 1 of 4: scanning positions at depth {depth} — position {position} of {total} ({percent}%)"},
    "phase2": {"fa": "مرحله ۲ از ۴: شناسایی موقعیت‌های حساس",
               "en": "Stage 2 of 4: finding key positions"},
    "phase3": {
        "fa": "مرحله ۳ از ۴: تحلیل عمیق با عمق {depth} — موقعیت حساس {position} از {total} ({percent}٪)",
        "en": "Stage 3 of 4: deep analysis at depth {depth} — key position {position} of {total} ({percent}%)"},
    "phase4": {"fa": "مرحله ۴ از ۴: دسته‌بندی نهایی حرکت‌ها",
               "en": "Stage 4 of 4: final move classification"},
    "phase_done": {"fa": "تحلیل کامل شد", "en": "Analysis complete"},
    "illegal_pgn_move": {"fa": "حرکت شماره {number} در PGN قانونی نیست.",
                         "en": "Move number {number} in the PGN is not legal."},
    "engine_no_position_result": {
        "fa": "Stockfish برای موقعیت {position} نتیجه‌ای برنگرداند.",
        "en": "Stockfish returned no result for position {position}."},
    "reason_wp_loss": {"fa": "افت مهم شانس برد", "en": "Large win-chance loss"},
    "reason_missed_win": {"fa": "احتمال از دست رفتن برد",
                          "en": "Possible missed win"},
    "reason_mate_change": {"fa": "تغییر نتیجه مات", "en": "Mate outcome changed"},
    "reason_sacrifice": {"fa": "احتمال قربانی تاکتیکی",
                         "en": "Possible tactical sacrifice"},
    "reason_tactical": {"fa": "حرکت تاکتیکی مشکوک",
                        "en": "Suspicious tactical move"},
    "profile_fast": {"fa": "سریع", "en": "Fast"},
    "profile_standard": {"fa": "استاندارد", "en": "Standard"},
    "profile_deep": {"fa": "عمیق", "en": "Deep"},
    "critical_moment_item": {
        "fa": "حرکت {number}  •  {player}  •  {san}  —  {classification}",
        "en": "Move {number}  •  {player}  •  {san}  —  {classification}"},
    "no_critical_moment": {
        "fa": "حرکت بحرانی مشخصی با آستانه‌های فعلی پیدا نشد.",
        "en": "No clear critical move found with the current thresholds."},
    "closing_app": {"fa": "در حال توقف تحلیل و بستن برنامه…",
                    "en": "Stopping analysis and closing…"},

    # --- Settings ---
    "settings_title": {"fa": "تنظیمات", "en": "Settings"},
    "settings_engine": {
        "fa": "موتور Stockfish به‌صورت محلی اجرا می‌شود و در تمام طول برنامه یک نمونه مشترک دارد.",
        "en": "Stockfish runs locally and one shared instance is used for the whole app."},
    "settings_depths": {
        "fa": "تحلیل کامل بازی: همه موقعیت‌ها با عمق ۱۵، موقعیت‌های حساس با عمق ۲۱ (ثابت و بدون دیالوگ انتخاب عمق).",
        "en": "Full-game analysis: every position at depth 15, key positions at depth 21 (fixed, no depth dialog)."},
    "settings_single_depth": {
        "fa": "انتخابگر عمق در صفحه بررسی فقط برای تحلیل تک‌موقعیت است.",
        "en": "The depth selector on the review page is only for single-position analysis."},
    "settings_cache": {
        "fa": "نتایج تحلیل موقعیت‌ها روی دیسک کش می‌شوند تا تحلیل دوباره یک بازی و گشایش‌های تکراری سریع شود؛ با عوض شدن فایل Stockfish کش قبلی کنار گذاشته می‌شود.",
        "en": "Position results are cached on disk so re-analyzing a game and repeated openings are fast; replacing the Stockfish binary discards the old cache."},
    "settings_log": {
        "fa": "خطاها در فایل chess_analyzer.log کنار برنامه ثبت می‌شوند.",
        "en": "Errors are logged with tracebacks to chess_analyzer.log next to the app."},
    "settings_language": {"fa": "زبان برنامه", "en": "App language"},
    "cache_stats": {"fa": "کش موقعیت‌ها: {entries} موقعیت ذخیره‌شده، {hits} استفاده مجدد",
                    "en": "Position cache: {entries} stored positions, {hits} reuses"},
    "clear_cache": {"fa": "پاک کردن کش موقعیت‌ها", "en": "Clear position cache"},

    # --- About ---
    "about_title": {"fa": "درباره ما", "en": "About"},
    "about_heading": {"fa": "درباره Chess Analyzer", "en": "About Chess Analyzer"},
    "about_text": {
        "fa": "تحلیل بازی‌های شطرنج با موتور Stockfish\n\nتحلیل کامل بازی: همه موقعیت‌ها با عمق ۱۵ و موقعیت‌های حساس با عمق ۲۱.",
        "en": "Chess game analysis powered by Stockfish\n\nFull-game analysis: every position at depth 15, key positions at depth 21."},
    "about_creator": {"fa": "توسعه‌دهنده", "en": "Developer"},
    "about_github": {"fa": "گیت‌هاب", "en": "GitHub"},
    "about_telegram": {"fa": "کانال تلگرام", "en": "Telegram channel"},
    "about_twitter": {"fa": "توییتر (X)", "en": "Twitter (X)"},
    "about_donate": {"fa": "حمایت مالی", "en": "Donate"},
    "about_placeholder": {"fa": "به‌زودی", "en": "Coming soon"},
    "about_support": {
        "fa": "خوشحال می‌شم ازم حمایت کنید! اگه این برنامه براتون مفید بوده، می‌تونید با رمز ارز حمایت کنید؛ آدرس دونیت رو همین پایین گذاشتم.\nهر حمایتی، هرچقدر کوچیک، برای ادامه توسعه برنامه خیلی ارزشمنده. ممنون از همراهی‌تون!",
        "en": "I'd be happy if you support me! If this app has been useful to you, you can support its development with cryptocurrency — the donation address is right below.\nEvery contribution, however small, means a lot for keeping the app growing. Thank you!"},
    "about_usdt_label": {"fa": "تتر (USDT) — شبکه: ترون (TRC20)",
                         "en": "USDT — Network: Tron (TRC20)"},
    "about_copy_address": {"fa": "کپی آدرس", "en": "Copy address"},
    "about_copied": {"fa": "کپی شد!", "en": "Copied!"},
    "about_usdt_warning": {
        "fa": "توجه: فقط روی شبکه ترون (TRC20) بفرستید؛ روی شبکه‌های دیگه نفرستید، چون مبلغ از دست می‌رود.",
        "en": "Warning: send only on the Tron (TRC20) network. Do not send on any other network, or the funds will be lost."},

    # --- Download / PGN messages ---
    "operation_failed": {"fa": "عملیات با خطا مواجه شد.", "en": "The operation failed."},
    "enter_username": {"fa": "نام کاربری Chess.com را وارد کنید.",
                       "en": "Enter your Chess.com username."},
    "enter_username_short": {"fa": "نام کاربری را وارد کنید.",
                             "en": "Enter a username."},
    "invalid_username_format": {"fa": "فرمت نام کاربری معتبر نیست.",
                                "en": "The username format is not valid."},
    "select_month_first": {"fa": "ابتدا یک ماه را انتخاب کنید.",
                           "en": "Select a month first."},
    "invalid_downloader_response": {"fa": "پاسخ دریافتی از دانلودر معتبر نیست.",
                                    "en": "The downloader response is not valid."},
    "no_archive_for_user": {"fa": "برای این کاربر آرشیوی پیدا نشد.",
                            "en": "No archive found for this user."},
    "no_public_archive": {"fa": "هیچ آرشیو عمومی پیدا نشد.",
                          "en": "No public archive was found."},
    "archives_found": {"fa": "{count} آرشیو ماهانه پیدا شد.",
                       "en": "{count} monthly archives found."},
    "pgn_not_downloaded": {"fa": "فایل PGN دانلود نشد.",
                           "en": "The PGN file was not downloaded."},
    "downloaded_file_missing": {"fa": "فایل دانلودشده پیدا نشد:\n{path}",
                                "en": "Downloaded file not found:\n{path}"},
    "download_success_status": {"fa": "دانلود موفق: {name} ({count} بازی)",
                                "en": "Downloaded: {name} ({count} games)"},
    "download_success_title": {"fa": "دانلود موفق", "en": "Download complete"},
    "download_success_body": {
        "fa": "فایل با موفقیت دانلود شد.\nتعداد بازی‌ها: {count}\nمسیر ذخیره:\n{path}",
        "en": "The file was downloaded successfully.\nGames: {count}\nSaved to:\n{path}"},
    "unknown_response": {"fa": "نوع پاسخ دریافتی شناخته‌شده نیست.",
                         "en": "Unknown response type."},
    "invalid_operation": {"fa": "نوع عملیات نامعتبر است.",
                          "en": "Invalid operation type."},
    "reading_file_title": {"fa": "در حال خواندن فایل", "en": "Reading file"},
    "wait_reading": {"fa": "لطفاً تا پایان خواندن فایل قبلی صبر کنید.",
                     "en": "Please wait for the previous file to finish loading."},
    "reading_pgn": {"fa": "در حال خواندن فایل PGN…", "en": "Reading PGN file…"},
    "games_count": {"fa": "تعداد بازی‌ها: {count}", "en": "Games: {count}"},
    "games_skipped": {"fa": " ({count} بازی خراب رد شد)",
                      "en": " ({count} broken games skipped)"},
    "file_read_error": {"fa": "خطا در خواندن فایل", "en": "Error reading file"},
    "file_not_found": {"fa": "فایل پیدا نشد:\n{path}",
                       "en": "File not found:\n{path}"},
    "no_valid_game_pgn": {"fa": "هیچ بازی معتبری در فایل PGN پیدا نشد.",
                          "en": "No valid game found in the PGN file."},
    "analysis_running_title": {"fa": "تحلیل در حال اجراست",
                               "en": "Analysis in progress"},
    "wait_analysis_end": {"fa": "لطفاً تا پایان یا لغو تحلیل فعلی صبر کنید.",
                          "en": "Please wait for the current analysis to finish or cancel it."},
    "wait_analysis_finish": {"fa": "لطفاً تا پایان تحلیل بازی فعلی صبر کنید.",
                             "en": "Please wait for the current game analysis to finish."},
    "choose_pgn_file": {"fa": "انتخاب فایل PGN", "en": "Choose PGN file"},
    "pgn_loaded": {"fa": "فایل PGN بارگذاری شد.\nتعداد بازی‌ها: {count}",
                   "en": "PGN file loaded.\nGames: {count}"},
    "select_game_title": {"fa": "انتخاب بازی", "en": "Select a game"},
    "select_game_table": {"fa": "ابتدا یک بازی را از جدول انتخاب کنید.",
                          "en": "Select a game from the table first."},
    "analysis_title": {"fa": "تحلیل", "en": "Analysis"},
    "select_game_analyze": {"fa": "ابتدا یک بازی انتخاب کنید.",
                            "en": "Select a game first."},
    "full_analysis_title": {"fa": "تحلیل کامل", "en": "Full analysis"},

    # --- Downloader / engine errors ---
    "err_username_format": {"fa": "فرمت نام کاربری Chess.com معتبر نیست.",
                            "en": "The Chess.com username format is not valid."},
    "err_archive_url": {"fa": "آدرس آرشیو معتبر نیست.",
                        "en": "The archive URL is not valid."},
    "err_archive_format": {"fa": "فرمت آدرس آرشیو ماهانه معتبر نیست.",
                           "en": "The monthly archive URL format is not valid."},
    "err_archive_owner": {"fa": "این آرشیو متعلق به نام کاربری واردشده نیست.",
                          "en": "This archive does not belong to the entered username."},
    "err_pgn_content": {"fa": "محتوای دانلودشده PGN معتبر نیست.",
                        "en": "The downloaded content is not valid PGN."},
    "err_games_owner": {"fa": "بازی‌های دانلودشده متعلق به نام کاربری واردشده نیستند.",
                        "en": "The downloaded games do not belong to the entered username."},
    "err_rate_limit": {
        "fa": "تعداد درخواست‌ها بیش از حد مجاز است. لطفاً چند دقیقه صبر کنید و دوباره امتحان کنید.",
        "en": "Too many requests. Please wait a few minutes and try again."},
    "err_not_found_chesscom": {"fa": "اطلاعات درخواستی در Chess.com پیدا نشد.",
                               "en": "The requested data was not found on Chess.com."},
    "err_timeout": {
        "fa": "زمان اتصال به Chess.com به پایان رسید. اتصال اینترنت خود را بررسی کنید.",
        "en": "Connecting to Chess.com timed out. Check your internet connection."},
    "err_connection": {
        "fa": "اتصال به Chess.com برقرار نشد. اینترنت یا دسترسی شبکه را بررسی کنید.",
        "en": "Could not connect to Chess.com. Check your internet or network access."},
    "err_server": {"fa": "خطای سرور Chess.com: {error}",
                   "en": "Chess.com server error: {error}"},
    "err_network": {"fa": "خطا در ارتباط با Chess.com: {error}",
                    "en": "Error communicating with Chess.com: {error}"},
    "err_response_invalid": {"fa": "پاسخ دریافتی از Chess.com معتبر نیست.",
                             "en": "The response from Chess.com is not valid."},
    "err_archives_missing": {"fa": "اطلاعات آرشیو در پاسخ Chess.com وجود ندارد.",
                             "en": "Archive data is missing from the Chess.com response."},
    "err_archives_structure": {"fa": "ساختار اطلاعات آرشیو معتبر نیست.",
                               "en": "The archive data structure is not valid."},
    "err_no_games_month": {"fa": "برای این ماه هیچ بازی‌ای پیدا نشد.",
                           "en": "No games found for this month."},
    "err_archive_date": {"fa": "امکان تشخیص سال و ماه آرشیو وجود ندارد.",
                         "en": "Could not determine the archive year and month."},
    "err_save_pgn": {"fa": "ذخیره فایل PGN با خطا مواجه شد:\n{error}",
                     "en": "Saving the PGN file failed:\n{error}"},
    "err_stockfish_dir": {"fa": "پوشه موتور Stockfish پیدا نشد:\n{path}",
                          "en": "Stockfish engine folder not found:\n{path}"},
    "err_stockfish_missing": {
        "fa": "فایل اجرایی Stockfish پیدا نشد. {expected} را داخل پوشه engine/stockfish قرار بده.",
        "en": "Stockfish executable not found. Put {expected} in the engine/stockfish folder."},
    "err_stockfish_file": {"fa": "فایل Stockfish وجود ندارد:\n{path}",
                           "en": "Stockfish file does not exist:\n{path}"},
    "err_stockfish_start": {"fa": "اجرای Stockfish ناموفق بود:\n{error}",
                            "en": "Stockfish failed to start:\n{error}"},
    "err_board_type": {"fa": "ورودی باید یک موقعیت معتبر chess.Board باشد.",
                       "en": "Input must be a valid chess.Board position."},
    "err_engine_inactive": {"fa": "موتور Stockfish فعال نیست.",
                            "en": "The Stockfish engine is not active."},
    "err_no_score": {"fa": "Stockfish برای این موقعیت امتیازی برنگرداند.",
                     "en": "Stockfish returned no score for this position."},
    "err_no_result": {"fa": "Stockfish نتیجه‌ای برنگرداند.",
                      "en": "Stockfish returned no result."},
    "err_engine_terminated": {
        "fa": "ارتباط با Stockfish قطع شد؛ موتور را دوباره راه‌اندازی کن.",
        "en": "Connection to Stockfish was lost; restart the engine."},
    "err_analysis_failed": {"fa": "تحلیل موقعیت با Stockfish ناموفق بود:\n{error}",
                            "en": "Position analysis with Stockfish failed:\n{error}"},
}
