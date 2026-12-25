# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-directory specification for NOVA (Midnight Aurora, Python 3.14 + PySide6)."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "config"), "config"),
    (str(ROOT / "logo"), "logo"),
    (str(ROOT / "app" / "ui" / "qml"), "app/ui/qml"),
    (str(ROOT / "app" / "ui" / "icons"), "app/ui/icons"),
    (str(ROOT / "browser_ext"), "browser_ext"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "packaging" / "THIRD_PARTY_LICENSES.txt"), "packaging"),
]
datas += collect_data_files(
    "PySide6",
    includes=[
        "qml/QtQml/**",
        "qml/QtQuick/qmldir",
        "qml/QtQuick/*.dll",
        "qml/QtQuick/*.qmltypes",
        "qml/QtQuick/Controls/**",
        "qml/QtQuick/Layouts/**",
        "qml/QtQuick/Templates/**",
        "qml/QtQuick/Window/**",
        "qml/QtQuick/NativeStyle/**",
        "plugins/platforms/**",
        "plugins/imageformats/**",
        "plugins/iconengines/**",
        "plugins/styles/**",
        "plugins/tls/**",
    ],
)

hiddenimports = (
    collect_submodules("backend")
    + collect_submodules("frontend")
    + collect_submodules("integrations")
    + [
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuickControls2",
        "PySide6.QtWidgets",
        "PySide6.QtSvg",
        "PySide6.QtNetwork",
        "nova_engine", "nova_backend", "nova_browser", "nova_credentials",
        "nova_providers", "nova_ai_router", "nova_safety", "nova_screen", "nova_voice_stream",
        "nova_annotations", "nova_qt", "ui.controller",
    ]
)

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT), str(ROOT / "app")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest", "unittest", "IPython", "tkinter", "_tkinter",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineQuick", "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DQuick",
        "PySide6.QtQuick3D", "PySide6.QtPdf", "PySide6.QtPdfWidgets",
        "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
        "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtVirtualKeyboard",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NOVA",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "logo" / "nova.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NOVA",
)
