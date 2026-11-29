#!/bin/bash
# Double-click this file in Finder to start the trip route mapper web page (macOS).
cd "$(dirname "$0")" || exit 1

mkdir -p .tmp

PYTHON=".venv/bin/python"
if [ ! -x "$PYTHON" ]; then
    echo "[ERROR] Virtual environment Python not found: $PYTHON"
    echo "[ERROR] Create it first:  uv venv && uv pip install -r requirements.txt"
    read -n 1 -s -r -p "Press any key to close this window."
    exit 1
fi

if [ ! -f ".env" ]; then
    echo "[WARN] .env not found. Create it with: GOOGLE_MAPS_API_KEY=your_key"
    echo
fi

echo "Starting Trip Route Mapper... the browser will open automatically."
echo "Close this window to stop the app."
echo
"$PYTHON" -m streamlit run app.py

echo
read -n 1 -s -r -p "App stopped. Press any key to close this window."
