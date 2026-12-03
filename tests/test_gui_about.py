"""Author credits (2.0): the 'Hakkında' dialog, the start screen's credits line, the report
footer, and the metadata files that carry the same facts (pyproject, CITATION.cff, LICENSE)."""

import os
import re
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QDialog, QLabel  # noqa: E402

from doe_gui import APP_NAME, APP_NAME_EN, __version__, about, engine, report  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from gui_support import dispose  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
AUTHOR = "Fırat Tekmanlı"
LINKS = {
    "mailto:toklutimur@gmail.com",
    "https://github.com/toklutimur",
    "https://www.linkedin.com/in/tekmanli",
    "https://www.youtube.com/@toklutimuur",
    "https://github.com/toklutimur/deney-tasarla-vi",
}


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    yield w
    dispose(w)


def _hrefs(html: str) -> set[str]:
    return set(re.findall(r'href="([^"]+)"', html))


def test_about_facts():
    assert (APP_NAME, APP_NAME_EN, __version__) == ("Deney Tasarla Vi", "Design Your Experiment Vi", "2.0.0")
    assert about.ABOUT["author"] == AUTHOR and about.ABOUT["license"] == "MIT"
    assert {url for _, url in about.all_links()} == LINKS
    assert about.credit_line() == "Deney Tasarla Vi 2.0 — Fırat Tekmanlı"


def test_about_dialog_opens_from_the_help_menu_and_shows_every_link(win, app):
    help_menu = next(a.menu() for a in win.menuBar().actions() if a.text() == "&Yardım")
    action = next(a for a in help_menu.actions() if a.text() == "Hakkında")
    assert win.findChild(QDialog, "aboutDialog") is None
    action.trigger()                                    # non-interactive: built, not exec'd
    dlg = win.findChild(QDialog, "aboutDialog")
    assert dlg is not None
    dlg.show()
    app.processEvents()
    try:
        assert dlg.isVisible() and dlg.windowTitle() == "Deney Tasarla Vi hakkında"
        body = dlg.findChild(QLabel, "aboutText")
        assert body.textFormat() == Qt.RichText and body.openExternalLinks()
        assert body.textInteractionFlags() & Qt.LinksAccessibleByMouse
        html = body.text()
        assert _hrefs(html) == LINKS                      # each link, clickable, nothing else
        for text in (AUTHOR, "toklutimur@gmail.com", "MIT", "Copyright (c) 2026", APP_NAME_EN, __version__):
            assert text in html, text
    finally:
        dlg.close()
        dlg.deleteLater()


def test_start_screen_has_the_credits_line(win, app):
    from doe_gui.start_page import StartPage

    lab = win.page(StartPage).credits
    assert lab.textFormat() == Qt.RichText and lab.openExternalLinks()
    assert AUTHOR in lab.text()
    assert _hrefs(lab.text()) == LINKS - {"https://github.com/toklutimur/deney-tasarla-vi"}


def test_report_carries_the_credit_line():
    p = engine.example_project()
    html, _ = report.build_report(p, None, None)
    assert about.credit_line() in html and about.ABOUT["repo"] in html
    assert report.page_credit() == about.credit_line()


def test_metadata_files_agree():
    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert lic.startswith("MIT License") and f"Copyright (c) 2026 {AUTHOR}" in lic
    cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert f'version: "{__version__}"' in cff and 'family-names: "Tekmanlı"' in cff and "license: MIT" in cff
    py = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{__version__}"' in py and AUTHOR in py and 'license = {text = "MIT"}' in py
    iss = (ROOT / "packaging" / "installer.iss").read_bytes()
    assert iss.startswith(b"\xef\xbb\xbf")             # ISCC reads a script without a BOM as ANSI
    iss = iss.decode("utf-8-sig")
    assert f"AppPublisher={AUTHOR}" in iss and "LicenseFile=" in iss
