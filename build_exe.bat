@echo off
cd /d "%~dp0"
echo Installing build deps...
python -m pip install -r requirements-dev.txt
if errorlevel 1 exit /b 1

echo Building Gattino.exe (windowed one-file)...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name Gattino ^
  --add-data "sprites;sprites" ^
  --add-data "sprites.json;." ^
  --hidden-import pygame ^
  --hidden-import PIL ^
  --hidden-import pynput.mouse ^
  gattino.py
if errorlevel 1 exit /b 1

echo.
echo Done: "%~dp0dist\Gattino.exe"
echo Double-click that file (or run_exe.bat) to launch.
