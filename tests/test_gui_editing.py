"""Worksheet paste and factor renames (QA cycle 2, defects D2, D3).

* D2: a paste lands in the column the user selected: Deney Adı takes text, Dahil/Hariç takes
  Dahil/Hariç, evet/hayır, yes/no, 1/0 (anything else is a Turkish error), and a paste that
  starts in Deney No / Çalışma Sırası is refused with the reason. Before, a paste into the
  first four columns was written into the first factor column.
* D3: renaming a factor renames it in every per-response model term (``fit.models``), a
  removed factor's terms are dropped, a renamed response keeps its model; an invalid term is a
  Turkish message (no English engine text)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui import engine  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.grids import apply_factor_items, apply_response_items, rename_term  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.analysis_page import AnalysisPage  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.project = engine.example_project()
    engine.simulate_example_responses(w.project)
    w.refresh_all()
    yield w
    dispose(w)


def _page(win):
    win.go_to(3)
    return win.page(WorksheetPage)


def test_paste_into_exp_name_lands_there(win):
    ws = _page(win)
    f0 = win.project.factor_names[0]
    before = [r[f0] for r in ws.rows[:2]]
    ws.table.setCurrentCell(0, ws.columns.index("exp_name"))
    QGuiApplication.clipboard().setText("7\nDeney B\n")
    ws.paste()
    assert [r["exp_name"] for r in ws.rows[:2]] == ["7", "Deney B"]
    assert [r[f0] for r in ws.rows[:2]] == before


def test_paste_into_include_parses_values(win):
    ws = _page(win)
    ws.table.setCurrentCell(0, ws.columns.index("include"))
    QGuiApplication.clipboard().setText("Hariç\nhayır\n0\nyes\nDahil\n")
    ws.paste()
    assert [r["include"] for r in ws.rows[:5]] == [False, False, False, True, True]
    n = len(win.messages)
    ws.table.setCurrentCell(0, ws.columns.index("include"))
    QGuiApplication.clipboard().setText("belki\n")
    ws.paste()
    assert ws.rows[0]["include"] is False   # unchanged
    title, text = win.messages[n]
    assert title == "Yapıştırma" and "Dahil/Hariç değeri anlaşılamadı" in text and "belki" in text


def test_paste_wide_block_from_exp_name_crosses_into_include(win):
    ws = _page(win)
    ws.table.setCurrentCell(0, ws.columns.index("exp_name"))   # Deney Adı, Çalışma Sırası, Dahil/Hariç
    QGuiApplication.clipboard().setText("X1\t99\tHariç\n")
    order = ws.rows[0]["run_order"]
    ws.paste()
    assert ws.rows[0]["exp_name"] == "X1" and ws.rows[0]["include"] is False
    assert ws.rows[0]["run_order"] == order                    # read-only column skipped
    assert "Çalışma Sırası" in ws.info.text()


@pytest.mark.parametrize("col", ["std_order", "run_order"])
def test_paste_into_read_only_column_is_refused(win, col):
    ws = _page(win)
    snapshot = [dict(r) for r in win.project.worksheet]
    undo = len(win.undo_stack)
    ws.table.setCurrentCell(0, ws.columns.index(col))
    QGuiApplication.clipboard().setText("5\t6\n")
    ws.paste()
    assert win.project.worksheet == snapshot and len(win.undo_stack) == undo
    title, text = win.messages[-1]
    assert title == "Yapıştırma" and "değiştirilemez" in text


def test_rename_term():
    r = {"Time": "Süre", "Catalyst": "Time"}
    assert rename_term("Time*Catalyst", r) == "Süre*Time"
    assert rename_term("Time^2", r) == "Süre^2"
    assert rename_term("Temperature", r) == "Temperature"


def test_rename_factor_renames_model_terms_and_fit_works(win):
    p = win.project
    p.fit["models"] = {"Yield": ["Temperature", "Time", "Catalyst", "Temperature*Time", "Time^2"]}
    items = [dict(f) for f in p.factors]
    items[1]["name"] = "Süre"
    apply_factor_items(p, items, {"Time": "Süre"})
    assert p.fit["models"]["Yield"] == ["Temperature", "Süre", "Catalyst", "Temperature*Süre", "Süre^2"]
    fits = engine.fit_all(p)
    assert fits["Yield"].model.term_names == ["1", "Temperature", "Süre", "Catalyst", "Temperature*Süre", "Süre^2"]


def test_gui_rename_through_factor_grid_then_fit(win, app):
    """The repro path: Modeli düzenle, rename in the Faktörler grid, Modeli uydur."""
    win.go_to(4)
    ed = win.page(AnalysisPage).open_model_editor("Yield")
    ed.set_term("Time*Catalyst", False)
    ed.apply()
    app.processEvents()
    win.go_to(1)
    app.processEvents()
    grid = win.current_page().grid
    row = [grid.table.item(i, 0).text() for i in range(grid.table.rowCount())].index("Time")
    grid.table.item(row, 0).setText("Süre")
    app.processEvents()
    assert "Süre" in win.project.fit["models"]["Yield"] and "Time" not in win.project.fit["models"]["Yield"]
    n = len(win.messages)
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    win.tasks.wait(120)
    assert set(win.fits) == {"Yield", "Impurity"} and win.messages[n:] == []


def test_removed_factor_drops_its_terms(win):
    p = win.project
    p.fit["models"] = {"Yield": ["Temperature", "Time", "Temperature*Time", "Catalyst"]}
    apply_factor_items(p, [dict(f) for f in p.factors if f["name"] != "Time"], {})
    assert p.fit["models"]["Yield"] == ["Temperature", "Catalyst"]
    engine.fit_all(p)


def test_rename_response_keeps_its_model(win):
    p = win.project
    p.fit["models"] = {"Yield": ["Temperature", "Time"]}
    items = [dict(r) for r in p.responses]
    items[0]["name"] = "Verim"
    apply_response_items(p, items, {"Yield": "Verim"})
    assert p.fit["models"] == {"Verim": ["Temperature", "Time"]}
    assert engine.fit_all(p)["Verim"].model.term_names == ["1", "Temperature", "Time"]


def test_invalid_model_term_is_turkish(win):
    p = win.project
    p.fit["models"] = {"Yield": ["Temperature", "Zaman*Temperature"]}
    with pytest.raises(engine.EngineInputError) as e:
        engine.fit_all(p)
    msg = str(e.value)
    assert "artık olmayan bir faktör" in msg and "'Zaman'" in msg
    assert "unknown factor" not in msg and "term" not in msg.replace("terim", "")
