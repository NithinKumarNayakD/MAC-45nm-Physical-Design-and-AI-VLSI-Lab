@echo off
title AI VLSI LAB Launcher
cd /d "%~dp0"

echo ============================================================
echo   AI VLSI LAB — Starting Local Ollama + EDA Agent + UI
echo ============================================================

if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    echo [0/3] Ensuring Local Ollama LLM Server ^(127.0.0.1:11434^)...
    powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 1 http://127.0.0.1:11434/api/tags | Out-Null } catch { Start-Process -WindowStyle Hidden '%LOCALAPPDATA%\Programs\Ollama\ollama.exe' -ArgumentList 'serve' }"
    timeout /t 2 /nobreak >nul
)

echo [1/3] Starting Local VLSI EDA Agent ^(127.0.0.1:8765^)...
start "AI VLSI LAB - Local EDA Agent" cmd /k "python -m agent.main"

timeout /t 2 /nobreak >nul

echo [2/3] Starting FastAPI Backend Server ^(127.0.0.1:8000^)...
start "AI VLSI LAB - FastAPI Backend" cmd /k "python -m backend.main"

echo [3/3] Starting React Frontend IDE ^(http://127.0.0.1:5173^)...
cd frontend
start "AI VLSI LAB - Frontend IDE" cmd /k "npm.cmd run dev"

timeout /t 3 /nobreak >nul
start http://127.0.0.1:5173

echo.
echo AI VLSI LAB is running!
echo - Web IDE:       http://127.0.0.1:5173
echo - FastAPI Docs:  http://127.0.0.1:8000/docs
echo - Local Agent:   http://127.0.0.1:8765/health
echo - Local AI:      http://127.0.0.1:11434
echo.
pause
