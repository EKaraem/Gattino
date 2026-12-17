@echo off
cd /d "%~dp0"
REM Python launcher. For the built exe instead, use run_exe.bat or dist\Gattino.exe
python -c "import PIL, pynput, pygame" 2>nul
if errorlevel 1 (
  echo Installing dependencies...
  python -m pip install -r requirements.txt
)
python gattino.py
