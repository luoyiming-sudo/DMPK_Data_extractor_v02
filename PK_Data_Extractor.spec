# -*- mode: python ; coding: utf-8 -*-
# 在项目根目录（与本文件、run_gui.py 同级）执行：
#   python -m PyInstaller --noconfirm PK_Data_Extractor.spec
# 或使用 build_portable.ps1
# 输出：dist/PK_Data_Extractor.exe（无控制台窗口的绿色单文件）

import os
from pathlib import Path

_ROOT = Path(os.getcwd()).resolve()
_entry = _ROOT / 'run_gui.py'
if not _entry.is_file():
    raise SystemExit(
        'PK_Data_Extractor.spec: 找不到 run_gui.py。\n'
        f'请在项目根目录执行 PyInstaller（当前 cwd={_ROOT}）。'
    )

a = Analysis(
    [str(_entry)],
    pathex=[str(_ROOT)],
    binaries=[],
    datas=[],
    hiddenimports=[
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
        'pk_automation._branding_generated',
        'pk_automation.config_manager',
        'pk_automation.gui.main_window',
        'pk_automation.gui.widgets.config_dialog',
        'pk_automation.gui.widgets.unparseable_hint_dialogs',
        'pk_automation.gui.widgets.file_drop_zone',
        'pk_automation.gui.modules.concentration_extraction',
        'pk_automation.extraction.pipeline',
        'pk_automation.extraction.bql_format',
        'pk_automation.extraction.excel_columns',
        'pk_automation.extraction.route_output',
        'pk_automation.extraction.sample_names',
        'pk_automation.extraction.filenames',
        'openpyxl.cell._writer',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name=os.environ.get('PK_EXE_NAME', 'PK_Data_Extractor'),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
