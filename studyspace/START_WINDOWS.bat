@echo off
setlocal
cd /d "%~dp0"
if exist ".venv-local\Scripts\python.exe" (
  .venv-local\Scripts\python.exe -c "import sys; assert sys.version_info >= (3,11)" >nul 2>&1
  if not errorlevel 1 goto ready
)
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -m venv .venv-local
) else (
  python -m venv .venv-local
)
if errorlevel 1 goto fail
:ready
.venv-local\Scripts\python.exe -c "import flask, waitress" >nul 2>&1
if errorlevel 1 (
  .venv-local\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto fail
)
start "" http://127.0.0.1:8000
.venv-local\Scripts\python.exe app.py
pause
exit /b
:fail
echo Install Python 3.11 or newer from python.org, enable PATH, and try again.
pause
