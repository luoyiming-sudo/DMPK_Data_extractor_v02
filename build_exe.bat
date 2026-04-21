@echo off
rem 使用项目根目录的相对路径。移动文件夹后：
rem   - 若 pip / pyinstaller 等 .exe 报「找不到旧路径 python」：运行 repair_venv_launchers_after_move.bat
rem   - 若仍异常：运行 fix_venv_after_move.bat 整夹重建 venv
setlocal
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
  echo [ERROR] venv not found at .\venv
  exit /b 1
)

venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install pyinstaller pandas openpyxl numpy PyQt5 xlrd

venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed ^
  --name "PK_Data_Extractor" ^
  run_gui.py

copy /Y "config.json" "dist\config.json" >nul

echo.
echo Build finished.
echo EXE: dist\PK_Data_Extractor.exe
echo Keep config.json next to exe for editable contact info.
endlocal
