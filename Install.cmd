@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "PIP_DISABLE_PIP_VERSION_CHECK=1"
set "BOOT=python"
where python >nul 2>&1 || set "BOOT=py -3"
if exist ".venv\Scripts\python.exe" goto deps
%BOOT% -c "import sys;sys.exit(sys.version_info < (3,11))" || goto need
%BOOT% -m venv .venv || goto fail
:deps
".venv\Scripts\python.exe" -m pip install --no-index --find-links wheels --require-hashes -r offline.txt || goto fail
".venv\Scripts\python.exe" jobscout.py demo || goto fail
echo Setup and offline demo complete. Open runs\demo\results.xlsx.
echo The Rust engine is a separate build. See START_HERE.md.
if /i not "%~1"=="--quiet" pause
exit /b 0
:need
echo Install Python 3.11 or newer with pip and venv, then retry.
:fail
echo Setup failed. See the output above.
if /i not "%~1"=="--quiet" pause
exit /b 1
