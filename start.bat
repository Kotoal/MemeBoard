@echo off
cd /d "%~dp0"
if exist .venv\ready.txt goto run
echo First start: installing libraries, please wait...
python -m venv .venv || goto failed
.venv\Scripts\python -m pip install --disable-pip-version-check -r requirements.txt || goto failed
echo ok> .venv\ready.txt
:run
start "" .venv\Scripts\pythonw.exe MemeBoard.pyw
exit /b
:failed
echo.
echo Installation failed. Check that Python 3.11 or newer is installed and added to PATH.
pause
