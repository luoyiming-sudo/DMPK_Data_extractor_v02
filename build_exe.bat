@echo off
setlocal
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
  echo [ERROR] venv not found at .\venv
  exit /b 1
)

venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install pyinstaller pandas openpyxl numpy PyQt5

venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed ^
  --name "PK_Data_Extractor" ^
  run_gui.py

copy /Y "config.json" "dist\config.json" >nul

echo.
echo Build finished.
echo EXE: dist\PK_Data_Extractor.exe
echo Keep config.json next to exe for editable contact info.
endlocal
