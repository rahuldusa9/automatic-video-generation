@echo off
title AutoVid AI - Video Generator
echo.
echo  ========================================
echo   AutoVid AI - AI Video Generator
echo  ========================================
echo.

:: Check if venv exists
if not exist "venv\Scripts\python.exe" (
    echo [!] Virtual environment not found. Creating...
    python -m venv venv
    echo [+] Installing dependencies...
    venv\Scripts\pip.exe install -r requirements.txt
)

:: Check if .env exists
if not exist ".env" (
    echo [!] .env file not found. Creating from template...
    copy .env.example .env
    echo [!] Please edit .env and add your API keys!
    echo.
    pause
)

echo [*] Starting server at http://localhost:8000
echo [*] Press Ctrl+C to stop
echo.

:: Start the server
venv\Scripts\python.exe main.py
pause
