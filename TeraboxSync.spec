# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Terabox Sync: one self-contained windowed .exe.

Build:  pyinstaller --noconfirm --clean TeraboxSync.spec
Output: dist/TeraboxSync.exe

The bundled Playwright *driver* (node.exe) is included so the app can drive the
user's installed Google Chrome; Chromium itself is NOT bundled (Chrome or Edge
is already on the PC).
"""

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH)

datas = [(str(ROOT / "terabox_sync" / "web"), "terabox_sync/web")]
binaries = []
hiddenimports = [
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "clr",
    "pythonnet",
    "clr_loader",
]

# pywebview (WebView2 .NET assemblies + injected JS), Playwright (node driver),
# pystray, watchdog and Pillow (incl. plugins) are collected with all their data.
for pkg in ("webview", "playwright", "pystray", "watchdog", "PIL"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

a = Analysis(
    ["run.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "numpy", "pytest"],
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
    name="TeraboxSync",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "app.ico"),
)
