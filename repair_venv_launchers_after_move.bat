@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
  echo [ERROR] 未找到 venv\Scripts\python.exe。请先运行 fix_venv_after_move.bat 创建虚拟环境。
  exit /b 1
)

echo 正在重建 venv\Scripts 下由 pip 安装的 .exe 启动器（修复移动文件夹后仍指向旧盘符的问题）...
echo 使用: python -m pip （不依赖 pip.exe）
echo.

venv\Scripts\python.exe -m pip install --upgrade pip
venv\Scripts\python.exe -m pip install --force-reinstall pip setuptools pyinstaller numpy PySide6

echo.
echo 可选：若其它命令行的 .exe 仍报错，对其所在包执行 force-reinstall，例如：
echo   venv\Scripts\python.exe -m pip install --force-reinstall pandas openpyxl xlrd
echo.
echo 完成。
endlocal
