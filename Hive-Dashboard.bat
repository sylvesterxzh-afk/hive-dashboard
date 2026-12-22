@echo off
rem Starts Hive Dashboard on this computer and opens it in the browser. The first start sets up its own Python environment.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" goto run
echo Setting up, this happens once...
py -3 -m venv .venv 2>nul || python -m venv .venv || goto failed
".venv\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto failed
:run
start "" ".venv\Scripts\pythonw.exe" server.py
ping -n 3 127.0.0.1 >nul
start "" "http://127.0.0.1:9940/"
exit /b
:failed
echo.
echo Setup failed. It needs Python 3.10 or newer (https://www.python.org/downloads/) and, this first time, the internet.
if exist .venv rmdir /s /q .venv
pause
