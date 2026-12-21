@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
if exist ".venv\Scripts\python.exe" goto localenv
py -3 -c "import sys;sys.exit(0 if sys.version_info>=(3,10) and sys.maxsize>2**32 else 1)" >nul 2>&1
if not errorlevel 1 goto launcher
python.exe -c "import sys;sys.exit(0 if sys.version_info>=(3,10) and sys.maxsize>2**32 else 1)" >nul 2>&1
if not errorlevel 1 goto onpath
echo Python 3.10+ x64 required. Install Python 3.11 x64 with pip, then try again.
echo https://www.python.org/downloads/windows/
pause
exit /b 1
:launcher
py -3 -E -s -B -X utf8 "app\desktop.py" install
goto result
:onpath
python.exe -E -s -B -X utf8 "app\desktop.py" install
goto result
:localenv
".venv\Scripts\python.exe" -E -s -B -X utf8 "app\desktop.py" install
:result
set "rc=%errorlevel%"
pause
exit /b %rc%
