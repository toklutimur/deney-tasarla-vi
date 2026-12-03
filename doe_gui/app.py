"""Entry point: ``python -m doe_gui [project.doeproj]`` / ``DeneyTasarlaVi.exe``.

Hidden flag ``--selftest OUT.json`` runs the example workflow (see
``doe_gui.selftest``) without showing a window and writes the results; the
installer acceptance test uses it to prove the frozen build works.
"""

from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime


def _log_path():
    from doe_gui.resources import user_data_dir

    return user_data_dir() / "deney_tasarla_vi.log"


def _excepthook(exc_type, exc, tb):
    """Last line of defence: log the traceback, show a Turkish message, keep running."""
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        with open(_log_path(), "a", encoding="utf-8") as fh:
            fh.write(f"\n--- {datetime.now().isoformat(timespec='seconds')}\n{text}")
    except OSError:
        pass
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QMessageBox

        from doe_gui import APP_NAME
        from doe_gui.texts import error_message

        if QApplication.instance() is not None:
            box = QMessageBox(QMessageBox.Critical, f"{APP_NAME} - beklenmeyen hata", "")
            box.setTextFormat(Qt.PlainText)
            box.setText(error_message(exc) + f"\n\nAyrıntılar günlük dosyasına yazıldı:\n{_log_path()}")
            box.exec()
    except Exception:  # noqa: BLE001
        pass


def make_app(argv=None):
    os.environ.setdefault("QT_API", "pyside6")
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and sys.platform == "win32":
        # the offscreen platform has no font database of its own on Windows: without this every
        # glyph renders as a box in screenshots and in the headless self-test
        os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
    from PySide6.QtWidgets import QApplication

    from doe_gui import APP_ID, APP_NAME

    app = QApplication.instance() or QApplication(list(argv or sys.argv[:1]))
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_ID)
    # Fusion + our own palette + a complete stylesheet: nothing may come from the OS palette
    # (under Windows dark mode it made 1.1's button labels white on white)
    from doe_gui import theme

    theme.apply(app, theme.DEFAULT)
    theme.follow_os_changes(app)
    return app


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        i = argv.index("--selftest")
        out = argv[i + 1] if i + 1 < len(argv) else "deney_tasarla_vi_selftest.json"
        from doe_gui.selftest import run_selftest

        return run_selftest(out)
    sys.excepthook = _excepthook
    app = make_app()
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DeneyTasarlaVi.App.2")
        except (AttributeError, OSError):
            pass
    from PySide6.QtCore import QSettings

    from doe_gui import APP_ID, theme

    # the saved theme before the splash, so the splash and the window share it
    saved = QSettings(QSettings.IniFormat, QSettings.UserScope, APP_ID, APP_ID).value("theme", theme.DEFAULT)
    theme.ensure(app, str(saved))
    splash = _splash()
    # heavy imports (scipy, matplotlib) happen here: several seconds on a cold start
    from doe_gui.mainwindow import MainWindow

    win = MainWindow()
    files = [a for a in argv if not a.startswith("-")]
    win.show()
    if splash is not None:
        splash.finish(win)
    open_startup_file(win, files)
    return app.exec()


def open_startup_file(win, files: list[str]) -> bool:
    """Open a double-clicked .doeproj. Never raises: a broken file shows a Turkish message and
    the app continues with an empty project."""
    if not files:
        return False
    try:
        return win.open_project(files[0], ask=False)
    except Exception as e:  # noqa: BLE001 - last resort; open_project already reports errors
        from doe_gui.texts import error_message

        win.show_message("Proje açılamadı", error_message(e))
        return False


def _splash():
    """Show the icon and a Turkish 'loading' line while the main window is imported."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QSplashScreen

    from doe_gui import APP_NAME, __version__
    from doe_gui.resources import asset

    from doe_gui import theme

    t = theme.tokens()
    pm = QPixmap(420, 240)
    pm.fill(QColor(t["sidebar"]))
    icon = QPixmap(str(asset("deney_tasarla_vi.png")))
    painter = QPainter(pm)
    if not icon.isNull():
        painter.drawPixmap(24, 56, icon.scaled(128, 128, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    painter.setPen(QColor(t["fg_strong"]))
    font = painter.font()
    font.setPointSize(20)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(170, 110, APP_NAME)
    font.setPointSize(10)
    font.setBold(False)
    painter.setFont(font)
    painter.drawText(172, 138, f"Sürüm {__version__}")
    painter.drawText(172, 170, "Yükleniyor...")
    painter.end()
    splash = QSplashScreen(pm)
    splash.show()
    QApplication.processEvents()
    return splash
