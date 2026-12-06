# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe for the installed public build.

Build with ``python scripts\\build_windows.py --installer``. The public bundle
uses Windows SAPI, so Piper/onnxruntime voice models are deliberately excluded;
the owner can build a private variant by removing that exclusion.
"""

from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "assets" / "snugger.ico"), "assets"),
    (str(ROOT / "assets" / "snugger.png"), "assets"),
]
datas += collect_data_files("faster_whisper")

binaries = []
binaries += collect_dynamic_libs("ctranslate2")

hiddenimports = [
    "pypdf",
    "pypdfium2",
    "pytesseract",
    "pptx",
    "docx",
    "openpyxl",
    "PIL.ImageGrab",
    "win32com.client",
    "win32com.shell",
    "pythoncom",
    "pywintypes",
    "win32clipboard",
    "win32crypt",
    "win32gui",
    "win32con",
    "winreg",
]
hiddenimports += collect_submodules("google.genai")
hiddenimports += collect_submodules("google.auth")

# Piper is GPL-3.0-or-later and is not part of the public requirements. It may
# still be installed in the owner's development venv, so exclude it explicitly.
excludes = [
    "piper",
    "piper.download_voices",
    "piper.phonemize_espeak",
    "torch",
    "transformers",
    "pandas",
    "scipy",
    "matplotlib",
    "tkinter",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebChannel",
    "PySide6.QtWebSockets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtCharts",
    "PySide6.QtDataVisualization",
    "PySide6.QtGraphs",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtSerialPort",
    "PySide6.QtSql",
    "PySide6.QtTest",
]

version_file = ROOT / "build" / "version_info.txt"

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Snugger",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "snugger.ico"),
    version=str(version_file) if version_file.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Snugger",
)
