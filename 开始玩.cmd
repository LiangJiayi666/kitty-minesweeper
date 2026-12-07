@echo off
setlocal
cd /d "%~dp0"
python -c "import numpy, pandas" >nul 2>nul
if errorlevel 1 (
    echo Python or game dependencies are unavailable.
    echo Install dependencies first:
    echo python -m pip install -r requirements.txt
    pause
    exit /b 1
)
python kittYminesweeper_for_wxz.py
if errorlevel 1 pause
