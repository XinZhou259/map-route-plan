@echo off
rem Double-click this file to start the trip route mapper web page.
rem Keep this file pure ASCII - non-ASCII characters break cmd.exe batch parsing.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found in PATH. Install Python 3 first.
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
python -m streamlit run app.py

echo.
echo App stopped. Press any key to close this window.
pause >nul
