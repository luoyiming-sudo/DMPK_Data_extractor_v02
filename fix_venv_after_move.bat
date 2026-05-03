@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo ===================================================================
echo  重建虚拟环境 venv（适用于：把整个项目文件夹移到别的盘或路径后）
echo  - 会删除当前目录下的 venv 文件夹并重新创建
echo  - 需要系统 PATH 中已有可用的 python（与 build_exe.bat 相同）
echo ===================================================================
echo.
set /p _ok=确认删除并重建 venv？输入 Y 继续，其它键退出: 
if /I not "%_ok%"=="Y" (
  echo 已取消。
  exit /b 0
)

if exist "venv" (
  echo 正在删除旧 venv ...
  rmdir /s /q "venv"
)

where python >nul 2>&1
if errorlevel 1 (
  echo [ERROR] 未找到 python，请先安装 Python 并加入 PATH。
  exit /b 1
)

echo 正在创建 venv ...
python -m venv venv
if errorlevel 1 (
  echo [ERROR] python -m venv 失败。
  exit /b 1
)

call "%~dp0venv\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install pyinstaller pandas openpyxl numpy PySide6 xlrd

echo.
echo 完成。可继续运行 build_exe.bat 打包，或直接用 venv 里的 Python 运行本工具。
endlocal
