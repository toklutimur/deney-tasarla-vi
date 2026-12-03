"""Wizard close question, report level count, abbreviated model terms (QA cycle 2, D8 D11 D13).

* D11: Kapat / Escape / X in the design wizard ask before throwing input away (Vazgeç keeps the
  wizard, Kapat closes it); with nothing changed there is no question. The message box is never
  shown (``main.ask`` is replaced), so the test cannot block.
* D8: the report names a qualitative factor's real level count ('Nitel (3 seviye)').
* D13: the model editor shows terms with the factors' abbreviations (unique ones only), the
  full term in the tooltip, and stores the real term strings.
* The wizard's renames reach ``fit.models`` (D3, the apply_wizard half)."""

import html
import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import shiboken6  # noqa: E402
from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui import engine  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.analysis_page import AnalysisPage  # noqa: E402
from doe_gui.pages.model_editor import term_abbreviations  # noqa: E402
from doe_gui.project import Project  # noqa: E402

LONG = "Sıcaklık İç Ortam Ölçümü Çok Uzun Bir Faktör Adı Denemesi ığüşöç"


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.show()
    yield w
    dispose(w)


class _Asker:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, text, yes_text, no_text):
        self.calls.append((text, yes_text, no_text))
        return self.answer


def _wizard_with_input(win, app):
    wiz = win.new_design()
    app.processEvents()
    wiz.tiles["rsm"].click()
    wiz.next()
    app.processEvents()
    t = wiz.responses.table
    t.item(t.rowCount() - 1, 0).setText("Verim")
    app.processEvents()
    return wiz


@pytest.mark.parametrize("how", ["escape", "kapat", "x"])
def test_wizard_asks_and_vazgec_keeps_input(win, app, how):
    wiz = _wizard_with_input(win, app)
    win.ask = asker = _Asker(False)            # Vazgeç
    if how == "escape":
        QTest.keyClick(wiz.responses.table, Qt.Key_Escape)
    elif how == "kapat":
        wiz.close_btn.click()
    else:
        wiz.close()
    app.processEvents()
    assert len(asker.calls) == 1 and asker.calls[0][1:] == ("Kapat", "Vazgeç")
    assert shiboken6.isValid(wiz) and wiz.isVisible() and "Verim" in wiz.project.response_names
    win.ask = asker = _Asker(True)             # Kapat
    wiz.close_btn.click()
    app.processEvents()
    assert len(asker.calls) == 1 and not wiz.isVisible()
    assert "Verim" not in win.project.response_names


def test_wizard_without_changes_closes_without_question(win, app):
    wiz = win.new_design()
    app.processEvents()
    win.ask = asker = _Asker(False)
    QTest.keyClick(wiz, Qt.Key_Escape)
    app.processEvents()
    assert asker.calls == [] and not wiz.isVisible()


def test_discarding_wizard_programmatically_does_not_ask(win, app):
    _wizard_with_input(win, app)
    win.ask = asker = _Asker(False)
    win.discard_wizard()
    assert asker.calls == [] and win.wizard is None


def test_apply_wizard_takes_renamed_models(win):
    win.project = engine.example_project()
    engine.simulate_example_responses(win.project)
    win.project.fit["models"] = {"Yield": ["Temperature", "Time"]}
    copy = Project.from_dict(win.project.to_dict())
    copy.fit["models"] = {"Yield": ["Temperature", "Süre"]}
    result = engine.generate_design(win.project)
    win.apply_wizard(copy, result)
    assert win.project.fit["models"] == {"Yield": ["Temperature", "Süre"]}


def test_report_names_real_level_count(win, tmp_path, app):
    p = engine.example_project()
    engine.simulate_example_responses(p)
    p.factors.append({"name": "Kat", "abbr": "Kat", "unit": "", "kind": "categorical", "levels": ["A", "B", "C"]})
    p.factors.append({"name": "Kat2", "abbr": "K2", "unit": "", "kind": "categorical", "levels": ["x", "y"]})
    for i, r in enumerate(p.worksheet):
        r["Kat"], r["Kat2"] = "ABC"[i % 3], "xy"[i % 2]
    win.project = p
    win.refresh_all()
    out = tmp_path / "r.html"
    win.export_report(str(out))
    win.tasks.wait(300)
    app.processEvents()
    text = html.unescape(re.sub(r"<[^>]+>", " ", out.read_text(encoding="utf-8")))
    assert re.search(r"Kat\s+Nitel \(3 seviye\)", text) and re.search(r"Kat2\s+Nitel \(2 seviye\)", text)
    assert "Nicel (sürekli)" in text and "Nitel (2 seviye)" in text


def _long_project():
    p = engine.example_project()
    engine.simulate_example_responses(p)
    names = [LONG + " A", LONG + " B", "Catalyst"]
    for f, n, a in zip(p.factors, names, ["SıcA", "SıcB", ""]):
        old = f["name"]
        f["name"], f["abbr"] = n, a
        for r in p.worksheet:
            r[n] = r.pop(old)
    return p


def test_model_editor_terms_use_abbreviations(win, app):
    win.project = _long_project()
    win.refresh_all()
    win.go_to(4)
    ed = win.page(AnalysisPage).open_model_editor("Yield")
    texts = [ed.terms.item(i).text() for i in range(ed.terms.count())]
    terms = [ed.terms.item(i).data(Qt.UserRole) for i in range(ed.terms.count())]
    assert texts == ["SıcA", "SıcB", "Catalyst", "SıcA*SıcB", "SıcA*Catalyst", "SıcB*Catalyst", "SıcA^2",
                     "SıcB^2", "Catalyst^2"]
    assert terms[3] == f"{LONG} A*{LONG} B" and len(set(texts)) == len(texts)
    assert html.escape(terms[3]) in ed.terms.item(3).toolTip()
    assert ed.terms.textElideMode() == Qt.ElideMiddle
    ed.set_term(terms[3], False)
    ed.apply()
    assert terms[3] not in win.project.fit["models"]["Yield"] and terms[4] in win.project.fit["models"]["Yield"]
    engine.fit_all(win.project)


def test_shared_or_empty_abbreviation_falls_back_to_name():
    p = Project()
    p.factors = [{"name": "Alpha", "abbr": "A"}, {"name": "Beta", "abbr": "A"}, {"name": "Gamma", "abbr": ""},
                 {"name": "Delta", "abbr": "Gamma"}, {"name": "Eps", "abbr": "E"}]
    assert term_abbreviations(p) == {"Eps": "E"}
