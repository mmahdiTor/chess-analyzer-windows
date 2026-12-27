@echo off
setlocal
cd /d "%~dp0"

set "OUTPUT=%~dp0..\ChessAnalyzer-source.zip"

if exist "%OUTPUT%" del /f /q "%OUTPUT%"

echo Creating ChessAnalyzer-source.zip ...
echo.

tar.exe -a -c -f "%OUTPUT%" ^
  --exclude="venv" --exclude="venv/*" --exclude="./venv" --exclude="./venv/*" ^
  --exclude=".venv" --exclude=".venv/*" --exclude="./.venv" --exclude="./.venv/*" ^
  --exclude="env" --exclude="env/*" --exclude="./env" --exclude="./env/*" ^
  --exclude="build" --exclude="build/*" --exclude="./build" --exclude="./build/*" ^
  --exclude="dist" --exclude="dist/*" --exclude="./dist" --exclude="./dist/*" ^
  --exclude=".git" --exclude=".git/*" --exclude="./.git" --exclude="./.git/*" ^
  --exclude="__pycache__" --exclude="*/__pycache__" --exclude="*/__pycache__/*" ^
  --exclude="*.exe" --exclude="*.dll" --exclude="*.pyd" --exclude="*.nnue" ^
  --exclude="*.pyc" --exclude="*.log" ^
  .

if errorlevel 1 (
    echo.
    echo ERROR: The zip file could not be created.
    echo Please send a screenshot of this window.
    pause
    exit /b 1
)

echo.
echo Done. The zip file was created next to the project folder:
echo %OUTPUT%
echo.
pause
