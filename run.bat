@echo off
rem Runs Qass from the source code. The first run installs what it needs.
cd /d "%~dp0"
python --version >nul 2>&1
if errorlevel 1 (
  echo Python is not installed. Opening the Microsoft Store - install Python, then run this file again.
  start "" "ms-windows-store://search/?query=Python"
  pause
  exit /b 1
)
if not exist ".setup_v4" (
  echo Setting up Qass - first run only, this takes a few minutes...
  echo.
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo Setup failed - see the messages above.
    pause
    exit /b 1
  )
  echo ok> .setup_v4
)
start "" pythonw main.py
