# امضای دیجیتال رایگان با SignPath Foundation

این پروژه متن‌باز است (مجوز MIT) و فایل اجرایی ویندوز آن به‌صورت
رایگان توسط [SignPath Foundation](https://signpath.org/) امضا می‌شود.
نام ناشر روی فایل امضاشده **SignPath Foundation** نمایش داده می‌شود.

مرحله امضا در `.github/workflows/build-windows.yml` آماده است و فقط
وقتی فعال می‌شود که متغیر `SIGNPATH_ORGANIZATION_ID` در ریپو تنظیم شده
باشد. تا آن زمان، ساخت برنامه مثل قبل بدون امضا انجام می‌شود و چیزی
خراب نمی‌شود.

## قدم‌های راه‌اندازی (یک بار)

### ۱. درخواست در SignPath

به صفحه برنامه متن‌باز SignPath برو و درخواست بده:
<https://signpath.org/apply> (یا از
<https://about.signpath.io/product/open-source> شروع کن).

مشخصات پروژه:

- **Repository:** https://github.com/mmahdiTor/chess-analyzer-windows
- **License:** MIT
- **Project description** (همین متن انگلیسی را بچسبان):

> Chess Analyzer is a free, open-source Windows desktop app (Python /
> PySide6) for analyzing chess games in the style of Chess.com Game
> Review. It downloads games from Chess.com (or opens PGN files),
> analyzes every move locally with the Stockfish engine, classifies
> moves (Brilliant, Great, Best, Excellent, Good, Book, Inaccuracy,
> Mistake, Miss, Blunder), and provides a game report plus move-by-move
> review in Persian and English. Builds are fully automated with GitHub
> Actions on GitHub-hosted runners, producing a standalone
> ChessAnalyzer.exe. The project is MIT-licensed; the bundled Stockfish
> engine remains under GPLv3.

احراز هویت دومرحله‌ای (MFA) را هم روی حساب GitHub و هم روی حساب
SignPath فعال کن؛ برای پروژه‌های متن‌باز لازم است.

### ۲. بعد از تأیید، در پنل SignPath

1. اپ **SignPath GitHub App** را روی ریپو نصب کن و به ریپو دسترسی بده.
2. سیستم ساخت مورد اعتماد **GitHub.com** را به سازمان اضافه و به پروژه
   وصل کن (Trusted Build System).
3. یک **Project** بساز با slug برابر `chess-analyzer-windows`.
4. یک **Artifact Configuration** پیش‌فرض بساز: ریشه از نوع
   `<zip-file>` و داخل آن فایل `ChessAnalyzer.exe` از نوع PE که باید
   امضا شود. (آرتیفکت گیت‌هاب همیشه zip است، برای همین ریشه zip-file
   است.)
5. یک **Signing Policy** بساز با slug برابر `release-signing` و آن را
   به گواهی SignPath Foundation وصل کن.
6. برای کاربر CI یک **API Token** با دسترسی submitter روی همین پروژه
   و سیاست بساز.

### ۳. تنظیمات ریپو در GitHub

در ریپو برو به **Settings → Secrets and variables → Actions**:

**Secret** (بخش Secrets):

| نام | مقدار |
| --- | --- |
| `SIGNPATH_API_TOKEN` | توکن API ساخته‌شده در قدم ۲ |

**Variable** (بخش Variables):

| نام | مقدار |
| --- | --- |
| `SIGNPATH_ORGANIZATION_ID` | شناسه سازمان (Organization ID) در SignPath |
| `SIGNPATH_PROJECT_SLUG` | `chess-analyzer-windows` (اختیاری؛ پیش‌فرض همین است) |
| `SIGNPATH_SIGNING_POLICY_SLUG` | `release-signing` (اختیاری؛ پیش‌فرض همین است) |

به محض اینکه `SIGNPATH_ORGANIZATION_ID` تنظیم شود، ساخت بعدی
(GitHub Actions → Build Windows) فایل exe را خودکار برای امضا ارسال
می‌کند، امضا را با `Get-AuthenticodeSignature` بررسی می‌کند و نسخه
امضاشده را داخل آرتیفکت `ChessAnalyzer-Windows` و صفحه Releases
می‌گذارد.

### نکته‌ها

- توکن API را هیچ‌وقت داخل کد یا فایل‌های ریپو ننویس؛ فقط در Secrets.
- امضا فقط برای بیلدهایی انجام می‌شود که روی رانرهای خود GitHub
  ساخته شده‌اند و از همین ورک‌فلو آمده‌اند.
- اگر SignPath درخواست را رد کرد یا شرطی گذاشت، متن پاسخشان را نگه دار
  تا بر اساس همان اصلاح کنیم.
