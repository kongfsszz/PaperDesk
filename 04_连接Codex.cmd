@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
if exist ".venv\Scripts\python.exe" goto localenv
echo Please run 01 first.
pause
exit /b 1
:localenv
".venv\Scripts\python.exe" -E -s -B -X utf8 "app\desktop.py" codex
:result
set "rc=%errorlevel%"
pause
exit /b %rc%
