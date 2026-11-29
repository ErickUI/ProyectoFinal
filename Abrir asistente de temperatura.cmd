@echo off
setlocal
cd /d "%~dp0asistente"
set "APP_PY=python"
if exist "..\.venv\Scripts\python.exe" set "APP_PY=..\.venv\Scripts\python.exe"
"%APP_PY%" -c "import streamlit, openai, dotenv, altair, pandas" 2>nul
if errorlevel 1 (
  echo Instala las dependencias con: python -m pip install -r requirements.txt
  pause
  exit /b 1
)
curl.exe --noproxy "*" -fsS --max-time 2 http://127.0.0.1:8505/_stcore/health >nul 2>nul
if not errorlevel 1 (
  start "" http://127.0.0.1:8505
  exit /b 0
)
"%APP_PY%" -m streamlit run app.py --server.address 127.0.0.1 --server.port 8505 --server.headless false --browser.serverAddress 127.0.0.1
if errorlevel 1 pause
