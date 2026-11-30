@echo off
setlocal
cd /d "%~dp0"
title Smart WiFi Analyzer

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto nopython

if not exist venv\Scripts\python.exe %PY% -m venv venv
if not exist venv\Scripts\python.exe goto fail
call venv\Scripts\activate.bat

if exist venv\.deps_ok goto run
echo Installing packages - first run only...
python -m pip install -r requirements-agent.txt
if errorlevel 1 goto fail
echo ok> venv\.deps_ok

:run
start "" /min cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:8765"
python local_app.py
pause
exit /b 0

:nopython
echo Python 3.10 or newer was not found. Install it from python.org and tick "Add python.exe to PATH".
pause
exit /b 1

:fail
echo Setup failed. Check your internet connection and Python installation.
pause
exit /b 1
