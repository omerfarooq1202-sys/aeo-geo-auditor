@echo off
REM ==========================================================================
REM  Double-click this file to start the AEO/GEO Auditor web interface (Windows).
REM  The first time, it sets everything up (this takes a minute).
REM  Close this window (or press Ctrl+C) to stop the auditor.
REM ==========================================================================

REM Go to the folder this file is in, wherever the project was saved.
cd /d "%~dp0"

REM First run only: create the private toolbox (.venv) and install the libraries.
if not exist ".venv\Scripts\python.exe" (
    echo First-time setup: installing what the auditor needs...
    python -m venv .venv || (
        echo.
        echo Python was not found. Install it from https://www.python.org/downloads/
        echo and tick "Add python.exe to PATH" during installation. Then try again.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

REM Open the browser after 3 seconds, giving the auditor time to start.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8000"

".venv\Scripts\python.exe" -m auditor.web
pause
