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
venv\Scripts\python.exe -m pip install pyinstaller pandas openpyxl numpy PySide6 xlrd

rem 打包前须生成品牌模块（宣传版 / 无宣传版）。推荐改用 build_portable.ps1 一次生成两个 exe。
rem 若仅用本脚本：先执行 venv\Scripts\python.exe tools\emit_branding.py --variant ads
venv\Scripts\python.exe tools\emit_branding.py --variant ads
if errorlevel 1 exit /b 1
set PK_EXE_NAME=PK_Data_Extractor
venv\Scripts\pyinstaller.exe --noconfirm --clean PK_Data_Extractor.spec
set PK_EXE_NAME=

copy /Y "config.json" "dist\config.json" >nul

echo.
echo Build finished.
echo EXE: dist\PK_Data_Extractor.exe
echo 无宣传版: 使用 build_portable.ps1 -Variant noads 或 both；宣传内容见 brand_settings.json
endlocal
