@echo off
setlocal
cd /d "%~dp0"
python "rpa\ejecutar.py" %*
set "BOT_RESULT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %BOT_RESULT%
