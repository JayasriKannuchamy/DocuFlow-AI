@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto deps
py -3.12 -V >nul 2>&1
if errorlevel 1 goto fallback
py -3.12 -m venv .venv
if errorlevel 1 goto fail
goto deps
:fallback
python -c "import sys; assert sys.version_info[:2]==(3,12)"
if errorlevel 1 goto needpython
python -m venv .venv
if errorlevel 1 goto fail
:deps
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import fastapi, uvicorn, openpyxl, tesserocr, PIL, pypdfium2" >nul 2>&1
if not errorlevel 1 goto run
echo Installing packages. Keep this window open.
"%PY%" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto fail
:run
echo Open http://127.0.0.1:8766/ and leave this window running.
"%PY%" app.py --open
if errorlevel 1 goto fail
exit /b 0
:needpython
echo Install Python 3.12 x64 with the launcher and PATH enabled. Then retry.
:fail
echo Startup failed. Check README.md for help.
pause
exit /b 1
