@echo off
cd /d "%~dp0"
if not exist "dist\Gattino.exe" (
  echo Gattino.exe not found. Build it first with build_exe.bat
  pause
  exit /b 1
)
start "" "%~dp0dist\Gattino.exe"
