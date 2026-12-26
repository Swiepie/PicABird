@echo off
cd /d "%~dp0"
fc /b requirements.txt .venv\ready.txt >nul 2>&1
if not errorlevel 1 goto start
echo Setting things up, this takes about a minute...
if exist .venv\Scripts\python.exe goto packages
py -3 -m venv .venv
if errorlevel 1 goto failed
:packages
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto failed
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements-formats.txt
if errorlevel 1 echo HEIC and RAW files do not work with this Python version. The rest of the app does.
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements-recognition.txt && .venv\Scripts\python.exe -m tools.get_model
if errorlevel 1 echo Bird recognition does not work with this Python version. The rest of the app does.
copy /y requirements.txt .venv\ready.txt >nul
:start
.venv\Scripts\python.exe run.py
if errorlevel 1 goto failed
exit /b
:failed
echo.
echo Something went wrong. Is Python 3.11 or newer installed (python.org) and are you online?
pause
