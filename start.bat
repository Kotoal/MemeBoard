@echo off
cd /d "%~dp0"
fc /b requirements.txt .venv\ready.txt >nul 2>nul && goto run
echo First start or an update: installing libraries, please wait...
if not exist .venv\Scripts\python.exe python -m venv .venv || goto failed
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt || goto failed
copy /y requirements.txt .venv\ready.txt >nul
:run
start "" .venv\Scripts\pythonw.exe MemeBoard.pyw
exit /b
:failed
echo.
echo Installation failed. Check that Python 3.11 or newer is installed and added to PATH.
pause
