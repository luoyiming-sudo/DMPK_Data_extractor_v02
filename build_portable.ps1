# 在项目根目录生成绿色免安装单文件 GUI：dist\PK_Data_Extractor.exe
# 用法：在资源管理器中右键「使用 PowerShell 运行」，或于本目录执行：
#   powershell -ExecutionPolicy Bypass -File .\build_portable.ps1

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$py = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    Write-Host '未找到 venv\Scripts\python.exe，请先创建虚拟环境并安装依赖。' -ForegroundColor Red
    exit 1
}

New-Item -ItemType Directory -Force -Path 'build\PK_Data_Extractor', 'dist' | Out-Null

& $py -m pip install -q pyinstaller
& $py -m PyInstaller --noconfirm PK_Data_Extractor.spec

if ($LASTEXITCODE -ne 0) {
    Write-Host 'PyInstaller 构建失败。' -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "完成: $(Join-Path $PSScriptRoot 'dist\PK_Data_Extractor.exe')" -ForegroundColor Green
