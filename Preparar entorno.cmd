@echo off
setlocal
cd /d "%~dp0"
python "preparar_entorno.py"
if errorlevel 1 (echo Preparacion incompleta.) else (echo Entorno preparado.)
pause
