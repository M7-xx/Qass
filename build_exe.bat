@echo off
rem Builds Qass.exe (one file) into this folder.
cd /d "%~dp0"
echo Building Qass.exe - this takes a few minutes...
python -m pip install -q -r requirements.txt pyinstaller
python tools\build.py exe
if errorlevel 1 (
  echo.
  echo Build failed - see the messages above.
  pause
  exit /b 1
)
move /y dist\Qass.exe Qass.exe >nul
echo.
echo Done! Qass.exe is ready in this folder.
explorer /select,"%~dp0Qass.exe"
