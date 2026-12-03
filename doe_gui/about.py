"""Author credits and the 'Hakkında' (About) dialog.

``ABOUT`` is the one place that holds the app's names, version, author, links and licence; the
dialog, the start screen's credits line, the report footer and the tests read it from here.
Every text below is static (never project data); it is still escaped where it goes into rich
text, so a later edit cannot turn a character into markup by accident. Qt only: the start screen
imports this module, so it must not pull in numpy or the engine (startup test).
"""

from __future__ import annotations

from html import escape

from doe_gui import APP_NAME, APP_NAME_EN, __version__

ABOUT = {
    "name": APP_NAME,
    "name_en": APP_NAME_EN,
    "version": __version__,
    "author": "Fırat Tekmanlı",
    "email": "toklutimur@gmail.com",
    "year": "2026",
    "license": "MIT",
    "repo": "https://github.com/toklutimur/deney-tasarla-vi",
    "links": (   # (label, url), in display order
        ("GitHub", "https://github.com/toklutimur"),
        ("LinkedIn", "https://www.linkedin.com/in/tekmanli"),
        ("YouTube", "https://www.youtube.com/@toklutimuur"),
    ),
}


def short_version() -> str:
    """'2.0' for '2.0.0' (the report footer)."""
    return ".".join(ABOUT["version"].split(".")[:2])


def credit_line() -> str:
    """Plain-text credit: 'Deney Tasarla Vi 2.0 — Fırat Tekmanlı' (report and PDF footer)."""
    return f"{ABOUT['name']} {short_version()} — {ABOUT['author']}"


def _a(url: str, label: str) -> str:
    return f'<a href="{escape(url, quote=True)}">{escape(label)}</a>'


def all_links() -> list[tuple[str, str]]:
    """Every link the credits show: e-mail, the profiles and the project repository."""
    return ([("E-posta", "mailto:" + ABOUT["email"])] + list(ABOUT["links"])
            + [("Proje deposu", ABOUT["repo"])])


def links_html(separator: str = " · ") -> str:
    """The e-mail (mailto) and profile links as escaped rich text."""
    parts = [_a("mailto:" + ABOUT["email"], ABOUT["email"])]
    parts += [_a(url, label) for label, url in ABOUT["links"]]
    return separator.join(parts)


def credits_html() -> str:
    """One line for the start screen: 'Geliştiren: <author> · e-mail · GitHub · ...'."""
    return f"Geliştiren: <b>{escape(ABOUT['author'])}</b> · " + links_html()


def about_html() -> str:
    """Body of the About dialog (static rich text, every value escaped)."""
    a = ABOUT
    return (f"<h2>{escape(a['name'])} {escape(a['version'])}</h2>"
            f"<p><i>{escape(a['name_en'])}</i></p>"
            "<p>Deney tasarımı (DoE) için masaüstü uygulaması: tasarım oluşturma, model uydurma (MLR / PLS), "
            "istenebilirlik tabanlı optimizasyon ve Monte Carlo ile hata olasılığı. Akademisyenler ve "
            "öğrenciler için ücretsiz ve açık kaynaklıdır.</p>"
            f"<p><b>Geliştiren:</b> {escape(a['author'])}<br>{links_html('<br>')}</p>"
            f"<p><b>Kaynak kodu:</b> {_a(a['repo'], a['repo'])}</p>"
            f"<p><b>Lisans:</b> {escape(a['license'])} — Copyright (c) {escape(a['year'])} {escape(a['author'])}</p>"
            "<p>Hesaplamaların tamamı açık kaynaklı <code>doe</code> motoruyla yapılır; komut satırı aracı "
            "(<code>python -m doe</code>) aynı sonuçları üretir. Arayüz: Qt (PySide6, LGPL). Grafikler: "
            "matplotlib. Excel: openpyxl.</p>")


def about_dialog(parent=None):
    """The 'Hakkında' dialog: the app icon, ``about_html`` in a label whose links open in the
    browser (``setOpenExternalLinks``), and a Kapat button. Returned unshown (the caller execs it;
    tests inspect it headless)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QVBoxLayout

    from doe_gui.resources import asset

    dlg = QDialog(parent)
    dlg.setObjectName("aboutDialog")
    dlg.setWindowTitle(f"{ABOUT['name']} hakkında")
    v = QVBoxLayout(dlg)
    row = QHBoxLayout()
    logo = QLabel()
    pm = QPixmap(str(asset("deney_tasarla_vi.png")))
    if not pm.isNull():
        logo.setPixmap(pm.scaled(96, 96, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    logo.setAlignment(Qt.AlignTop)
    row.addWidget(logo)
    body = QLabel(about_html())
    body.setObjectName("aboutText")
    body.setTextFormat(Qt.RichText)
    body.setWordWrap(True)
    body.setOpenExternalLinks(True)
    body.setTextInteractionFlags(Qt.TextBrowserInteraction)
    body.setMinimumWidth(420)
    row.addWidget(body, 1)
    v.addLayout(row)
    bb = QDialogButtonBox(QDialogButtonBox.Close)
    bb.button(QDialogButtonBox.Close).setText("Kapat")
    bb.rejected.connect(dlg.reject)
    v.addWidget(bb)
    return dlg
