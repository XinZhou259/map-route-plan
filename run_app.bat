@echo off
rem Double-click this file to start the trip route mapper web page.
rem Keep this file pure ASCII - non-ASCII characters break cmd.exe batch parsing.
cd /d "%~dp0"

if not exist ".tmp" mkdir ".tmp"
set "TMPDIR=%TEMP%"
set "TEMP=%TEMP%"
set "TMP=%TEMP%"

set "PYTHON=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
    echo [ERROR] Virtual environment Python not found: %PYTHON%
    echo [ERROR] Create or repair the .venv folder, then try again.
    pause
    exit /b 1
)

if not exist ".env" (
    echo [WARN] .env not found. Create it with: GOOGLE_MAPS_API_KEY=your_key
    echo.
)

echo Starting Trip Route Mapper... the browser will open automatically.
echo Close this window to stop the app.
echo.
"%PYTHON%" -m streamlit run app.py

echo.
echo App stopped. Press any key to close this window.
pause >nul
