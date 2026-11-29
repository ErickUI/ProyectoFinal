@echo off
setlocal
cd /d "%~dp0"
python -X utf8 -u "iot\laboratorio.py" --contenedores
if errorlevel 1 pause
endlocal
