@echo off
REM Launch PartsCarFinder on localhost and open it in the browser.
REM Zero dependencies - just needs Python 3.10+. Close this window or Ctrl+C to stop.
setlocal
cd /d "%~dp0"
title PartsCarFinder

set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo Python 3.10+ not found. Install it from https://www.python.org/downloads/ and re-run.
  pause
  exit /b 1
)

echo Starting PartsCarFinder... your browser will open once it's up. Ctrl+C to stop.
%PY% -u server.py --open
if errorlevel 1 pause
endlocal
