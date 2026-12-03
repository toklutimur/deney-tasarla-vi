"""Headless GUI tests for qualitative factors with more than 2 levels (1.5): the factor grid
takes any number of levels, the worksheet shows and checks them, the Analiz coefficient table
has one row per non-reference level plus the reference row, the optimisation page and the
report show the levels."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402

from doe_gui import engine  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.analysis_page import AnalysisPage  # noqa: E402
from doe_gui.pages.factors_page import FactorsPage  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402
from doe_gui.project import Project  # noqa: E402

LEVELS = ["Water", "EtOH", "MeCN"]
EFFECT = {"Water": 1.0, "EtOH": 6.0, "MeCN": 2.0}


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.resize(1400, 900)
    yield w
    dispose(w)


def qual_project() -> Project:
    p = Project()
    p.name = "Çözücü"
    p.factors = [{"name": "Solvent", "abbr": "Sol", "unit": "", "kind": "categorical", "levels": list(LEVELS)},
                 {"name": "Temp", "abbr": "T", "unit": "°C", "kind": "continuous", "low": 20, "high": 60}]
    p.responses = [{"name": "Y", "abbr": "Y", "unit": "%"}]
    p.design.update({"type": "full_factorial", "model": "quadratic", "center_points": 3, "seed": 1})
    engine.apply_design(p, engine.generate_design(p))
    for i, row in enumerate(p.worksheet):
        t = (float(row["Temp"]) - 40) / 20
        row["Y"] = EFFECT[row["Solvent"]] + 1.5 * t + 0.05 * ((i * 7) % 5 - 2)
    p.fit["model"] = "interaction"
    p.goals = {"Y": {"goal": "maximize", "low": 0, "target": 8, "high": None, "weight": 1, "critical": False}}
    return p


def test_factor_grid_takes_three_levels(win, app):
    win.go_to(1)
    page = win.page(FactorsPage)
    page.grid.add_row("Solvent")
    combo = page.table.cellWidget(0, 3)
    combo.setCurrentIndex(combo.findData("categorical"))
    app.processEvents()
    app.processEvents()
    assert win.project.factors[0]["levels"] == ["A", "B"]
    page.table.item(0, 4).setText("Water, EtOH; MeCN")
    app.processEvents()
    app.processEvents()
    assert win.project.factors[0]["levels"] == LEVELS
    assert page.table.item(0, 4).text() == "Water, EtOH, MeCN"
    assert win.project.validate_factors() == [] and not win.messages
    page.table.item(0, 4).setText("Water")
    app.processEvents()
    assert win.messages and "en az iki seviyesini" in win.messages[-1][1]
    assert win.project.factors[0]["levels"] == LEVELS          # a bad entry does not change the levels
    page.table.item(0, 4).setText("a, b, a")
    app.processEvents()
    assert "farklı olmalı" in win.messages[-1][1]


def test_worksheet_shows_and_checks_levels(win, app):
    win.set_project(qual_project(), None)
    win.go_to(3)
    ws = win.page(WorksheetPage)
    col = ws.columns.index("Solvent")
    shown = {ws.table.item(i, col).text() for i in range(ws.table.rowCount())}
    assert shown == set(LEVELS)                                 # 3 x 2 corners + 3 centre runs
    assert ws.table.rowCount() == 9
    tip = ws.table.horizontalHeaderItem(col).toolTip()
    assert "Water, EtOH, MeCN" in tip
    assert ws._set_value({}, "Solvent", "Acetone") == "'Solvent' için seviye şunlardan biri olmalı: Water, EtOH, MeCN."
    row = {}
    assert ws._set_value(row, "Solvent", " MeCN ") is None and row["Solvent"] == "MeCN"


def test_analysis_coefficient_rows_per_level(win, app):
    win.set_project(qual_project(), None)
    win.go_to(4)
    page = win.page(AnalysisPage)
    page.run_fit()
    assert win.tasks.wait(300)
    assert not [m for m in win.messages if m[0] != "Onay"], win.messages
    t = page.coef_table
    terms = [t.item(i, 0).text() for i in range(t.rowCount())]
    assert terms[:4] == ["Sabit", "Solvent[EtOH]", "Solvent[MeCN]", "Solvent[Water] (referans)"]
    assert "Solvent[EtOH]*Temp" in terms and "Solvent[MeCN]*Temp" in terms
    # the reference row has its effect, SE, CI and p, as the fit gives them
    ref, = win.fits["Y"].model.reference_coefficients
    from doe_gui.pages.base import fmt

    cells = [t.item(3, c).text() for c in range(1, 6)]
    assert cells == [fmt(ref[k]) for k in ("coef", "se", "ci_low", "ci_high", "p")]
    assert ref["se"] > 0 and ref["ci_low"] < ref["coef"] < ref["ci_high"]
    fig = page.coef_canvas.figure
    ticks = [x.get_text() for x in fig.axes[0].get_xticklabels()]
    assert any(x.endswith("(ref)") for x in ticks) and len(ticks) == len(terms) - 1   # constant left out
    an = win.fits["Y"].model.anova
    assert an["regression"]["df"] == 5                           # 2 + 1 + 2 (k - 1 per qualitative column)


def test_optimize_page_qualitative_row(win, app):
    win.set_project(qual_project(), None)
    win.fits = engine.fit_all(win.project)
    win.go_to(5)
    page = win.page(OptimizePage)
    page.refresh()
    ft = page.factor_table
    editable = Qt.ItemIsEditable
    assert not (ft.item(0, 1).flags() & editable) and not (ft.item(0, 2).flags() & editable)  # no range
    assert ft.item(0, 3).flags() & editable                    # 'Sabit' takes a level
    assert "Water, EtOH, MeCN" in ft.item(0, 3).toolTip()
    res = engine.run_optimization(win.project, win.fits)
    assert res["x_natural"]["Solvent"] == "EtOH"


def test_report_lists_levels_escaped(win, app):
    from doe_gui import report

    p = qual_project()
    p.factors[0]["levels"] = ["Water", "<b>EtOH</b>", "MeCN"]
    for row in p.worksheet:
        if row["Solvent"] == "EtOH":
            row["Solvent"] = "<b>EtOH</b>"
    html, _ = report.build_report(p, engine.fit_all(p), None)
    assert "Water, &lt;b&gt;EtOH&lt;/b&gt;, MeCN" in html and "<b>EtOH</b>" not in html
    assert "Solvent[&lt;b&gt;EtOH&lt;/b&gt;]" in html and "Solvent[Water] (referans)" in html
    # the reference row carries its SE and CI in the report as well (no empty cells)
    import re

    row = re.search(r"<tr><td[^>]*>Solvent\[Water\] \(referans\)</td>(.*?)</tr>", html).group(1)
    cells = re.findall(r"<td[^>]*>(.*?)</td>", row)
    assert len(cells) == 5 and all(c.strip() not in ("", "-") for c in cells), cells
