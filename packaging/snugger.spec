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
    get_package_paths,
)

ROOT = Path(SPECPATH).parent

datas = [
    (str(ROOT / "assets" / "snugger.ico"), "assets"),
    (str(ROOT / "assets" / "snugger.png"), "assets"),
]
datas += collect_data_files("faster_whisper")

binaries = []
binaries += collect_dynamic_libs("ctranslate2")
# Qt's normal hook discovers its own paths by importing QtCore. Explicitly
# include the platforms used by the GUI and smoke checks even if a build host
# has an incomplete Windows graphics or system DLL installation.
_, qt_root = get_package_paths("PySide6")
qt_platforms = Path(qt_root) / "plugins" / "platforms"
for name in ("qwindows.dll", "qoffscreen.dll"):
    platform = qt_platforms / name
    if not platform.is_file():
        raise FileNotFoundError(f"Qt platform plugin not found: {platform}")
    binaries.append((str(platform), "PySide6/plugins/platforms"))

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
# Qt uses the Windows ICU API. Keep system copies out of the distribution.
a.binaries = [
    entry for entry in a.binaries
    if not (
        Path(entry[1]).parent.name.lower() == "system32"
        and Path(entry[1]).name.lower().startswith("icu")
    )
]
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
