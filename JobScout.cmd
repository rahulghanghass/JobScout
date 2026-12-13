@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
 echo Run Install.cmd first.
 exit /b 1
)
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
".venv\Scripts\python.exe" jobscout.py %*
exit /b %errorlevel%
