from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_submodules


ROOT = Path(SPECPATH).parent
FRONTEND = ROOT / "frontend" / "dist"
PACKAGING = ROOT / "packaging"

if not (FRONTEND / "index.html").is_file():
    raise RuntimeError("Build the frontend before running PyInstaller: npm run build")

hidden_imports = sorted(set(
    collect_submodules("app")
    + collect_submodules("uvicorn")
    + ["multipart", "multipart.multipart"]
))

icon = None
if sys.platform == "win32" and (PACKAGING / "varven.ico").is_file():
    icon = str(PACKAGING / "varven.ico")
elif sys.platform == "darwin" and (PACKAGING / "varven.icns").is_file():
    icon = str(PACKAGING / "varven.icns")

analysis = Analysis(
    [str(ROOT / "backend" / "varven_desktop.py")],
    pathex=[str(ROOT / "backend")],
    binaries=[],
    datas=[(str(FRONTEND), "frontend/dist")],
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest", "IPython", "matplotlib", "pandas", "polars", "pyarrow",
        "scipy", "sklearn", "tensorflow", "tensorboard", "torch",
        "PyQt5", "PyQt6", "PySide2", "PySide6",
    ],
    noarchive=False,
)

pyz = PYZ(analysis.pure)

executable = EXE(
    pyz,
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    [],
    name="VarVEn",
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
    icon=icon,
)

if sys.platform == "darwin":
    application = BUNDLE(
        executable,
        name="VarVEn.app",
        icon=icon,
        bundle_identifier="org.varven.desktop",
        info_plist={
            "CFBundleName": "VarVEn",
            "CFBundleDisplayName": "VarVEn",
            "CFBundleShortVersionString": "0.1.0",
            "NSHighResolutionCapable": True,
        },
    )
