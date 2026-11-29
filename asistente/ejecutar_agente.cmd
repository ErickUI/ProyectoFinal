@echo off
setlocal
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" -X utf8 agente.py %1 %2
) else (
  python -X utf8 agente.py %1 %2
)
exit /b %errorlevel%
