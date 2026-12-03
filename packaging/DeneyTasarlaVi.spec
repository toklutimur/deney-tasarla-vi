# PyInstaller spec for Deney Tasarla Vi: onedir, windowed (no console).
# Run through packaging/build.ps1, which sets the dist/work paths.
# Data files the frozen app needs at runtime (the self-test checks them):
#   doe/design/ff_table.json   fractional-factorial generator table
#   examples/*.json, examples/make_responses.py   the example project
#   doe_gui/assets/*           window icon
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "doe" / "design" / "ff_table.json"), "doe/design"),
    (str(ROOT / "examples" / "design.json"), "examples"),
    (str(ROOT / "examples" / "fit.json"), "examples"),
    (str(ROOT / "examples" / "optimize.json"), "examples"),
    (str(ROOT / "examples" / "make_responses.py"), "examples"),
    (str(ROOT / "doe_gui" / "assets"), "doe_gui/assets"),
]

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    # matplotlib picks its Qt backend at runtime; the example script imports csv/json at runtime;
    # the main window builds its document windows by module name (mainwindow.PAGE_CLASSES), which
    # PyInstaller cannot see: every doe_gui module is listed explicitly
    hiddenimports=["matplotlib.backends.backend_qtagg", "openpyxl", "csv"] + collect_submodules("doe_gui"),
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "PyQt5", "PyQt6", "IPython", "pandas", "pytest", "PySide6.QtWebEngineCore",
              "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia",
              "PySide6.QtNetwork", "PySide6.QtPdf", "scipy.stats", "matplotlib.tests", "numpy.tests",
              "scipy.special.tests"],
    noarchive=False,
)
# Qt parts a widgets-only app never loads: software OpenGL fallback (20 MB), Quick/QML, PDF,
# virtual keyboard, Qt translations (the UI text is our own). Fewer files = faster first start
# (on-access AV scanning) and a smaller installer. The frozen --selftest in build.ps1 and
# packaging/test_installer.ps1 prove the trimmed build still starts and computes.
DROP = ("opengl32sw", "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard", "qtvirtualkeyboard",
        "qmltooling", "qpdf", "Qt6Network", "QtNetwork")


def _keep(entry):
    dest = entry[0].replace("\\", "/")
    if "/translations/" in dest or dest.endswith(".qm"):
        return False
    return not any(tag in dest for tag in DROP)


a.binaries = [b for b in a.binaries if _keep(b)]
a.datas = [d for d in a.datas if _keep(d)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DeneyTasarlaVi",
    console=False,
    icon=str(ROOT / "packaging" / "deney_tasarla_vi.ico"),
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="DeneyTasarlaVi")
