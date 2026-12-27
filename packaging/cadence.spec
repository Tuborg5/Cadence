# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller specification for CADENCE (DAP-01)."""

block_cipher = None

a = Analysis(
    ["../cadence/__main__.py"],
    pathex=[".."],
    binaries=[],
    datas=[],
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
)

app = BUNDLE(
    exe,
    name="CADENCE.app",
    bundle_identifier="com.cadence.dap01",
    info_plist={
        "CFBundleDisplayName": "CADENCE",
        "CFBundleShortVersionString": "0.1.0",
        "NSHighResolutionCapable": True,
    },
)
