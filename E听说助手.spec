# -*- mode: python ; coding: utf-8 -*-

# E听说助手 - 单文件、无控制台、自定义无边框现代化界面
# 使用 SPECPATH 保证源码目录整体移动到任意位置后仍可打包。
import os

HERE = SPECPATH

a = Analysis(
    [os.path.join(HERE, 'app.py')],
    pathex=[HERE],
    binaries=[],
    datas=[(os.path.join(HERE, 'embed'), 'embed')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['numpy', 'pandas', 'matplotlib', 'scipy', 'PyQt5', 'PyQt6', 'PySide6'],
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
    name='E听说助手',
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
    icon=os.path.join(HERE, 'embed', 'assets', 'app.ico'),
)
