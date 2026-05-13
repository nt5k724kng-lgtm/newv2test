@echo off
title RLBOT - Rocket League Auto-Offer Engine
color 0B

echo.
echo ================================================
echo    RLBOT  ^|  Rocket League Auto-Offer Engine
echo ================================================
echo.

:: Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found. Install Python 3.10+ from python.org
    pause
    exit /b 1
)

:: Install dependencies if needed
echo [*] Checking dependencies...
pip install flask requests pycryptodome --quiet

echo [*] Starting RLBOT...
echo.
python main.py

pause
