# 在项目根目录生成绿色免安装单文件 GUI。
# 用法：
#   powershell -ExecutionPolicy Bypass -File .\build_portable.ps1
#   powershell -ExecutionPolicy Bypass -File .\build_portable.ps1 -Variant ads
#   powershell -ExecutionPolicy Bypass -File .\build_portable.ps1 -Variant noads
# -Variant both（默认）：依次生成 dist\PK_Data_Extractor.exe（宣传版）与 dist\PK_Data_Extractor_NoAds.exe（无宣传版）
# 宣传文案与开关见仓库根目录 brand_settings.json；打包前由 tools\emit_branding.py 写入 _branding_generated.py

param(
    [ValidateSet('ads', 'noads', 'both')]
    [string] $Variant = 'both'
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$py = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    Write-Host '未找到 venv\Scripts\python.exe，请先创建虚拟环境并安装依赖。' -ForegroundColor Red
    exit 1
}

New-Item -ItemType Directory -Force -Path 'build\PK_Data_Extractor', 'dist' | Out-Null

& $py -m pip install -q pyinstaller

function Invoke-OneBuild {
    param(
        [Parameter(Mandatory = $true)][string] $BrandingVariant,
        [Parameter(Mandatory = $true)][string] $ExeBaseName
    )
    & $py (Join-Path $PSScriptRoot 'tools\emit_branding.py') '--variant' $BrandingVariant
    if ($LASTEXITCODE -ne 0) {
        throw "emit_branding.py failed ($BrandingVariant)"
    }
    $env:PK_EXE_NAME = $ExeBaseName
    try {
        & $py -m PyInstaller --noconfirm PK_Data_Extractor.spec
        if ($LASTEXITCODE -ne 0) {
            throw "PyInstaller failed ($ExeBaseName)"
        }
    }
    finally {
        Remove-Item Env:\PK_EXE_NAME -ErrorAction SilentlyContinue
    }
    Write-Host "完成: $(Join-Path $PSScriptRoot "dist\$ExeBaseName.exe")" -ForegroundColor Green
}

if ($Variant -eq 'both') {
    Invoke-OneBuild -BrandingVariant 'ads' -ExeBaseName 'PK_Data_Extractor'
    Invoke-OneBuild -BrandingVariant 'noads' -ExeBaseName 'PK_Data_Extractor_NoAds'
}
elseif ($Variant -eq 'ads') {
    Invoke-OneBuild -BrandingVariant 'ads' -ExeBaseName 'PK_Data_Extractor'
}
else {
    Invoke-OneBuild -BrandingVariant 'noads' -ExeBaseName 'PK_Data_Extractor_NoAds'
}
