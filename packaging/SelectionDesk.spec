# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs

SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent
ICON = None
if sys.platform == "win32":
    ICON = str(ROOT / "app.ico")
elif sys.platform == "darwin":
    _icns = SPEC_DIR / "app.icns"
    if _icns.exists():
        ICON = str(_icns)

binaries = []
binaries += collect_dynamic_libs("rawpy")
binaries += collect_dynamic_libs("pillow_heif")

a = Analysis(
    [str(ROOT / "selection_desk.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=[(str(ROOT / "app.ico"), "."),
           (str(ROOT / "aesthetic.py"), ".")],
    hiddenimports=["send2trash", "pillow_heif", "_pillow_heif"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "torch", "transformers", "cv2", "av", "onnxruntime",
        "matplotlib", "yt_dlp", "PySide6.QtWebEngineCore",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SelectionDesk",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=ICON,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="SelectionDesk",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="SelectionDesk.app",
        icon=ICON,
        bundle_identifier="io.github.yimengqianxiao.cullbench",
        info_plist={
            "CFBundleName": "CullBench",
            "CFBundleDisplayName": "CullBench",
            "CFBundleShortVersionString": os.environ.get("CULLBENCH_VERSION", "0.1.0"),
            "NSHighResolutionCapable": True,
        },
    )
