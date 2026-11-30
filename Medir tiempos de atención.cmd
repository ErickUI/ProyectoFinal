@echo off
setlocal
cd /d "%~dp0"
set "APP_PY=python"
if exist ".venv\Scripts\python.exe" set "APP_PY=.venv\Scripts\python.exe"
curl.exe --noproxy "*" -fsS --max-time 2 http://127.0.0.1:8506/_stcore/health >nul 2>nul
if not errorlevel 1 (
  start "" http://127.0.0.1:8506
  exit /b 0
)
"%APP_PY%" -m streamlit run pruebas\consola.py --server.address 127.0.0.1 --server.port 8506 --server.headless false
if errorlevel 1 pause
