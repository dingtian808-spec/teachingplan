# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 打包配置 - 授课计划自动生成工具
使用方法: pyinstaller build_exe.spec
"""

import sys
from pathlib import Path

block_cipher = None

# 需要打包的数据文件
datas = [
    ('config/settings.yaml', 'config'),
    ('config/holidays.yaml', 'config'),
]

# 隐藏导入（PyInstaller 可能检测不到的模块）
hiddenimports = [
    'yaml',
    'docx',
    'pdfplumber',
    'pydantic',
    'PIL',
    'PIL.Image',
    'PIL.ImageEnhance',
    'tkinter',
    'tkinter.filedialog',
    'tkinter.messagebox',
    'tkinter.ttk',
    'pdfminer',
    'pdfminer.pdfdocument',
    'pdfminer.pdfparser',
    'pdfminer.pdfinterp',
    'pdfminer.converter',
    'pdfminer.layout',
    'pdfminer.pdfpage',
    'chardet',
]

a = Analysis(
    ['src/main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'pytesseract',
        'matplotlib',
        'numpy',
        'scipy',
        'pandas',
        'curses',
        'test',
        'setuptools',
        'pip',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='授课计划生成器——225-2026-2beta',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,  # 显示控制台窗口，方便查看日志
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # 如需图标，添加 ico 文件路径
)
