@echo off
rem Makes dist\MemeBoard-Setup.exe. Run start.bat once before this.
cd /d "%~dp0"
.venv\Scripts\python -m pip install --disable-pip-version-check -q pyinstaller pytest || exit /b 1
.venv\Scripts\python -m pytest -q tests || exit /b 1
.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --windowed --noupx --log-level WARN ^
  --name MemeBoard-Setup --specpath build --icon "%CD%\memeboard\icon.ico" ^
  --add-data "%CD%\memeboard\icon.ico;memeboard" --add-data "%CD%\memeboard\logo.png;memeboard" ^
  --collect-data customtkinter MemeBoard.pyw
