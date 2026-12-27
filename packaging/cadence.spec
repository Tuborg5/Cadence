# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for CADENCE (DAP-01)."""

import re
import sys
from pathlib import Path

block_cipher = None

SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parent
INIT_TEXT = (REPO_ROOT / "cadence" / "__init__.py").read_text(encoding="utf-8")
VERSION_MATCH = re.search(r'__version__\s*=\s*"([^"]+)"', INIT_TEXT)
APP_VERSION = VERSION_MATCH.group(1) if VERSION_MATCH else "0.1.0"

ASSETS_DIR = REPO_ROOT / "cadence" / "assets"
if sys.platform == "win32":
    APP_ICON = str(ASSETS_DIR / "cadence.ico")
elif sys.platform == "darwin":
    APP_ICON = str(ASSETS_DIR / "cadence.icns")
else:
    APP_ICON = str(ASSETS_DIR / "cadence.png")

a = Analysis(
    [str(REPO_ROOT / "cadence" / "__main__.py")],
    pathex=[str(REPO_ROOT)],
    binaries=[],
    datas=[
        (str(ASSETS_DIR), "cadence/assets"),
    ],
    hiddenimports=[
        "cadence.audio.mpv_engine",
        "cadence.audio.gst_engine",
        "mutagen.flac",
        "mutagen.wave",
        "mutagen.mp4",
        "mutagen.mp3",
        "mutagen.oggvorbis",
        "mutagen.oggopus",
        "PIL._tkinter_finder",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "scipy", "pandas"],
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
    name="cadence",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    icon=APP_ICON if Path(APP_ICON).exists() else None,
)

app = BUNDLE(
    exe,
    name="CADENCE.app",
    icon=str(ASSETS_DIR / "cadence.icns") if (ASSETS_DIR / "cadence.icns").exists() else None,
    bundle_identifier="com.cadence.dap01",
    info_plist={
        "CFBundleDisplayName": "CADENCE",
        "CFBundleShortVersionString": APP_VERSION,
        "LSApplicationCategoryType": "public.app-category.music",
        "NSHighResolutionCapable": True,
    },
)
