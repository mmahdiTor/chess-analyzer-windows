<p align="center">
  <img src="image/logo.png" width="128" alt="Chess Analyzer logo">
</p>

# Chess Analyzer

**English** · [فارسی](#فارسی)

A Windows desktop app for Chess.com-style game review: download your
Chess.com games (or open a PGN file), analyze every move locally with
Stockfish, and review the game move by move — in Persian (RTL) or
English (LTR), switchable live from the sidebar.

![Dashboard](screenshots/dashboard-fa-v3.png)

| Game report | Move-by-move review (FA) | Move-by-move review (EN) |
|---|---|---|
| ![Report](screenshots/report-fa-v3.png) | ![Review FA](screenshots/review-fa-v3.png) | ![Review EN](screenshots/review-en-v3.png) |

## Features

- **Chess.com import** — enter a username, pick a monthly archive and
  download its games (validated: archive ownership + real PGN content),
  or open any local `.pgn` file. Multiple players' games can be loaded
  and reviewed.
- **Automatic full-game analysis** — starts as soon as a game is opened,
  with no depth dialog. Every position is scanned at **depth 15**, then
  only important/suspicious positions are re-analyzed at **depth 21**.
  The single-position depth selector on the review page is separate and
  never changes this policy.
- **Move classification** — Brilliant, Great, Best, Excellent, Good,
  Book, Inaccuracy, Mistake, Miss and Blunder (Great and Excellent are
  distinct), with PNG badges on the board, per-player accuracy, all ten
  counts, an evaluation graph and a key-moment card on the report page.
- **Move-by-move review** — big board with eval bar, navigation buttons
  under the board, played move / evaluation / best move / best-branch
  evaluation / engine branch, classified move list, and an interactive
  board for exploring variations without overwriting the original game.
- **Fast re-analysis** — position results are cached on disk
  (`%LOCALAPPDATA%\ChessAnalyzer\position_cache.sqlite3` on Windows),
  namespaced by the Stockfish binary, so re-analyzing a game and common
  openings is nearly instant. One shared Stockfish process is reused
  for the whole session and closed cleanly on exit; analysis can be
  cancelled at any time.
- **Persian / English** — full UI localization with live switching and
  RTL/LTR layouts; the choice is remembered between sessions.

## Download (Windows exe)

No Python and no separate Stockfish install needed: download
`ChessAnalyzer-Windows.zip` from the
[Releases](https://github.com/mmahdiTor/chess-analyzer-windows/releases)
page (or the **ChessAnalyzer-Windows** artifact of the latest
[Build Windows](https://github.com/mmahdiTor/chess-analyzer-windows/actions)
run), unzip it and run `ChessAnalyzer.exe`. Stockfish 17.1 is bundled
inside. Release builds are code-signed for free by the
[SignPath Foundation](https://signpath.org/) (publisher shown as
"SignPath Foundation"); see [SIGNING.md](SIGNING.md). Until signing is
enabled, Windows SmartScreen may warn on first run: click **More info**
-> **Run anyway**.

## Install and run (from source)

Requirements: Python 3.10+ and a Stockfish executable.

```bat
pip install -r requirements.txt
python main.py
```

Put the Stockfish binary in `engine/stockfish/` (for example
`engine/stockfish/stockfish.exe` on Windows). Download Stockfish from
<https://stockfishchess.org/download/>.

## Tests

```bat
python -m unittest discover -s tests -v
```

Headless UI screenshots (no Stockfish needed) can be regenerated with:

```bat
set QT_QPA_PLATFORM=offscreen
python tools/make_screenshots.py screenshots
```

## Project layout

- `main.py` — entry point
- `ui/main_window.py` — main window, sidebar navigation, pages
- `ui/i18n.py` — every user-visible string (Persian + English)
- `ui/app_config.py` — creator / GitHub / Telegram / donate details
  shown on the About page
- `ui/chess_board.py` — board rendering and interaction
- `ui/game_analyzer.py` — full-game analysis worker, chart, eval bar
- `ui/analysis_logic.py` — classification, accuracy, opening book,
  position cache (GUI-free and unit-tested)
- `engine/engine_service.py` — Stockfish process management
- `chesscom_downloader.py` — Chess.com archive download + validation

Errors are logged with tracebacks to `chess_analyzer.log` next to the app.

## Credits and license

This project's own code is licensed under the [MIT License](LICENSE)
(copyright © 2026 Gelon).

Chess analysis is powered by [Stockfish](https://stockfishchess.org/),
the open-source chess engine. Stockfish is licensed under the
[GNU General Public License v3](https://www.gnu.org/licenses/gpl-3.0.html);
its source code is available from the Stockfish project. The
[python-chess](https://github.com/niklasf/python-chess) library is also
GPL-licensed. These components keep their own licenses — the MIT
license above covers only this project's code. If you redistribute the
standalone executable (which bundles Stockfish and python-chess), you
must comply with the GPL obligations for those components, including
providing their license texts and offering their corresponding source
code.

---

<a id="فارسی"></a>

## فارسی

**Chess Analyzer** یک برنامه دسکتاپ ویندوزی برای بررسی بازی‌های شطرنج
به سبک بخش Game Review در Chess.com است: بازی‌ها را از Chess.com دانلود
کنید (یا فایل PGN باز کنید)، همه حرکت‌ها را به‌صورت محلی با Stockfish
تحلیل کنید و بازی را حرکت‌به‌حرکت بررسی کنید — به فارسی (راست‌به‌چپ) یا
انگلیسی (چپ‌به‌راست)، با قابلیت تعویض زنده زبان از نوار کناری.

### امکانات

- **دریافت از Chess.com** — با وارد کردن نام کاربری و انتخاب آرشیو
  ماهانه، بازی‌ها دانلود می‌شوند (با اعتبارسنجی تعلق آرشیو و محتوای
  واقعی PGN)؛ فایل PGN محلی هم قابل باز کردن است و بازی چند بازیکن
  مختلف را می‌توان بارگذاری و بررسی کرد.
- **تحلیل خودکار کامل بازی** — به محض باز کردن بازی و بدون دیالوگ
  انتخاب عمق شروع می‌شود: همه موقعیت‌ها با **عمق ۱۵** و فقط
  موقعیت‌های مهم/مشکوک با **عمق ۲۱** دوباره تحلیل می‌شوند. انتخابگر
  عمق تک‌موقعیت در صفحه بررسی جداست و این سیاست را تغییر نمی‌دهد.
- **طبقه‌بندی حرکت‌ها** — درخشان، عالی، بهترین، بسیار خوب، خوب، کتابی،
  نادقیق، اشتباه، از دست دادن برد و اشتباه فاحش (عالی و بسیار خوب
  متمایزند)، با نشان PNG روی صفحه، دقت هر دو بازیکن، شمارش هر ۱۰ دسته،
  نمودار ارزیابی و کارت لحظه کلیدی در صفحه گزارش.
- **بررسی حرکت‌به‌حرکت** — صفحه بزرگ با نوار ارزیابی، دکمه‌های ناوبری
  زیر صفحه، حرکت انجام‌شده / ارزیابی / بهترین حرکت / ارزیابی بهترین
  شاخه / شاخه موتور، لیست طبقه‌بندی‌شده حرکت‌ها و صفحه تعاملی برای
  کاوش شاخه‌ها بدون بازنویسی بازی اصلی.
- **تحلیل دوباره سریع** — نتایج موقعیت‌ها روی دیسک کش می‌شوند و با
  عوض شدن فایل Stockfish کش قبلی کنار گذاشته می‌شود؛ تحلیل دوباره یک
  بازی و گشایش‌های تکراری تقریباً فوری است. یک فرایند مشترک Stockfish
  در کل برنامه استفاده و هنگام خروج تمیز بسته می‌شود و تحلیل هر لحظه
  قابل لغو است.
- **فارسی / انگلیسی** — ترجمه کامل رابط کاربری با تعویض زنده و
  چیدمان راست‌به‌چپ/چپ‌به‌راست؛ انتخاب زبان بین اجراها حفظ می‌شود.

### دانلود نسخه ویندوز (exe)

بدون نیاز به پایتون و بدون نصب جداگانه Stockfish: فایل
`ChessAnalyzer-Windows.zip` را از صفحه
[Releases](https://github.com/mmahdiTor/chess-analyzer-windows/releases)
دانلود کنید (یا آرتیفکت **ChessAnalyzer-Windows** از آخرین اجرای
[Build Windows](https://github.com/mmahdiTor/chess-analyzer-windows/actions))،
از حالت فشرده خارج کنید و `ChessAnalyzer.exe` را اجرا کنید. Stockfish
نسخه 17.1 داخل برنامه قرار دارد. نسخه‌های انتشار به‌صورت رایگان توسط
[SignPath Foundation](https://signpath.org/) امضای دیجیتال می‌شوند
(نام ناشر «SignPath Foundation» نمایش داده می‌شود)؛ راهنما در
[SIGNING.md](SIGNING.md) است. تا فعال شدن امضا، ممکن است ویندوز
(SmartScreen) در اجرای اول هشدار بدهد: روی **More info** و بعد
**Run anyway** کلیک کنید.

### نصب و اجرا (از سورس)

پیش‌نیاز: پایتون ۳٫۱۰ یا جدیدتر و فایل اجرایی Stockfish.

```bat
pip install -r requirements.txt
python main.py
```

فایل اجرایی Stockfish را داخل پوشه `engine/stockfish/` بگذارید
(مثلاً `engine/stockfish/stockfish.exe` در ویندوز). دانلود Stockfish:
<https://stockfishchess.org/download/>

### تست‌ها

```bat
python -m unittest discover -s tests -v
```

### اعتبار و مجوز

کد خود این پروژه تحت [مجوز MIT](LICENSE) منتشر شده است
(کپی‌رایت © 2026 Gelon).

تحلیل شطرنج با موتور متن‌باز [Stockfish](https://stockfishchess.org/)
انجام می‌شود که تحت مجوز
[GNU GPL نسخه ۳](https://www.gnu.org/licenses/gpl-3.0.html) منتشر شده
است و سورس آن از پروژه Stockfish در دسترس است. کتابخانه
[python-chess](https://github.com/niklasf/python-chess) هم تحت مجوز GPL
است. این اجزا مجوز خودشان را حفظ می‌کنند و مجوز MIT بالا فقط کد این
پروژه را پوشش می‌دهد. اگر نسخه اجرایی مستقل (که Stockfish و
python-chess داخلش قرار دارند) را توزیع می‌کنید، باید تعهدات GPL آن
اجزا، از جمله ارائه متن مجوز و سورس متناظرشان، را رعایت کنید.

مشخصات سازنده، گیت‌هاب، تلگرام و لینک حمایت مالی در یک جای واحد —
`ui/app_config.py` — قرار می‌گیرد و در صفحه «درباره ما» نمایش داده
می‌شود.

---

## درباره توسعه‌دهنده و حمایت مالی

توسعه‌دهنده: **Gelon**

- گیت‌هاب: https://github.com/mmahdiTor/chess-analyzer-windows
- کانال تلگرام: https://t.me/HACK_AMNIAT_TOO
- توییتر (X): https://x.com/World2676534819

خوشحال می‌شم ازم حمایت کنید! اگه این برنامه براتون مفید بوده، می‌تونید
با رمز ارز حمایت کنید. هر حمایتی، هرچقدر کوچیک، برای ادامه توسعه
برنامه خیلی ارزشمنده.

**تتر (USDT) — شبکه: ترون (TRC20):**

```
TMpDBizpQ1L6hmUq4wpoTsrPAfNvZqSaqb
```

> توجه: فقط روی شبکه ترون (TRC20) بفرستید؛ روی شبکه‌های دیگه
> نفرستید، چون مبلغ از دست می‌رود.

## About the developer & donations

Developer: **Gelon**

- GitHub: https://github.com/mmahdiTor/chess-analyzer-windows
- Telegram channel: https://t.me/HACK_AMNIAT_TOO
- Twitter (X): https://x.com/World2676534819

I'd be happy if you support me! If this app has been useful to you, you
can support its development with cryptocurrency. Every contribution,
however small, means a lot for keeping the app growing.

**USDT — Network: Tron (TRC20):**

```
TMpDBizpQ1L6hmUq4wpoTsrPAfNvZqSaqb
```

> Warning: send only on the Tron (TRC20) network. Do not send on
> any other network, or the funds will be lost.
