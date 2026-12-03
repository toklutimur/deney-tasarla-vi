"""Derived responses and per-response exclusions in the GUI: live derived responses (read-only
computed worksheet column, Yanıtlar 'Formül' column) and per-response exclusions (toggled in the
worksheet, Ctrl+H)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from doe_gui import engine, theme  # noqa: E402
from doe_gui.project import Project  # noqa: E402


def test_excluded_for_one_response_equals_a_missing_value_in_that_response():
    p = engine.example_project()
    for r in p.worksheet[2:4]:
        r["excluded_for"] = ["Yield"]
    fits = engine.fit_all(p)
    ref = Project.from_dict(p.to_dict())
    for r in ref.worksheet:
        if r.pop("excluded_for", None):
            r["Yield"] = None
    ref_fits = engine.fit_all(ref)
    np.testing.assert_allclose(fits["Yield"].model.coef, ref_fits["Yield"].model.coef, rtol=0, atol=1e-12)
    assert len(fits["Yield"].observed) == len(p.worksheet) - 2
    assert len(fits["Impurity"].observed) == len(ref_fits["Impurity"].observed) == len(p.worksheet)


# --- GUI --------------------------------------------------------------------------------------
pytest.importorskip("PySide6")

from PySide6.QtCore import QItemSelectionModel, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import RESPONSES, WORKSHEET, MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    w.resize(1400, 900)
    yield w
    dispose(w)


def settle(app):
    for _ in range(3):
        app.processEvents()


def _ratio_window(win, app):
    p = engine.example_project()
    p.responses.append({"name": "Ratio", "abbr": "R", "unit": "", "formula": "[Yield] / [Impurity]", "derived": True})
    p.recompute_derived()
    win.set_project(p, None)
    win.go_to(WORKSHEET)
    settle(app)
    return win.current_page()


def test_derived_column_is_read_only_tinted_and_follows_an_input_edit(win, app):
    ws = _ratio_window(win, app)
    c_r, c_y = ws.columns.index("Ratio"), ws.columns.index("Yield")
    assert ws.table.horizontalHeaderItem(c_r).text() == "= Ratio"
    assert "[Yield] / [Impurity]" in ws.table.horizontalHeaderItem(c_r).toolTip()
    cell = ws.table.item(0, c_r)
    assert not cell.flags() & Qt.ItemIsEditable and ws.table.item(0, c_y).flags() & Qt.ItemIsEditable
    assert cell.background().color().name() == theme.color("derived")
    assert ws.table.item(0, c_y).background().style() == Qt.NoBrush          # measured columns unchanged
    row = ws.rows[0]
    before = row["Ratio"]
    ws.table.item(0, c_y).setText("50")
    assert row["Yield"] == 50.0 and row["Ratio"] == 50.0 / row["Impurity"] != before
    assert ws.table.item(0, c_r).text() == f"{50.0 / row['Impurity']:.4g}"
    assert win.undo() and ws.rows[0]["Ratio"] == before and ws.rows[0]["Yield"] != 50.0   # one undo step
    n = len(win.undo_stack)
    ws.table.item(0, c_r).setText("7")                                         # typing is refused
    assert ws.rows[0]["Ratio"] == before and len(win.undo_stack) == n
    assert win.messages[-1][0] == "Formülle hesaplanan sütun"


def test_paste_and_delete_skip_the_derived_column(win, app):
    ws = _ratio_window(win, app)
    c_y = ws.columns.index("Yield")
    QGuiApplication.clipboard().setText("10\t20\t99\n30\t40\t99")             # Yield, Impurity, Ratio
    ws.table.setCurrentCell(0, c_y)
    ws.paste()
    r0, r1 = ws.rows[0], ws.rows[1]
    assert (r0["Yield"], r0["Impurity"], r0["Ratio"]) == (10.0, 20.0, 0.5)
    assert (r1["Yield"], r1["Impurity"], r1["Ratio"]) == (30.0, 40.0, 0.75)
    assert "2 hücre formülle hesaplanan" in ws.info.text()
    sm = ws.table.selectionModel()
    sm.select(ws.model.index(0, ws.columns.index("Ratio")), QItemSelectionModel.ClearAndSelect)
    ws.clear_selected()
    assert ws.rows[0]["Ratio"] == 0.5


def test_formula_entered_in_the_responses_grid(win, app):
    _ratio_window(win, app)
    win.go_to(RESPONSES)
    settle(app)
    grid = win.current_page().grid
    assert grid.table.horizontalHeaderItem(8).text() == "Formül"
    grid.table.item(1, 8).setText("Yield * 2")                                 # Impurity becomes derived
    settle(app)
    p = win.project
    assert p.responses[1]["formula"] == "[Yield] * 2" and p.responses[1]["derived"] is True
    assert all(r["Impurity"] == r["Yield"] * 2 for r in p.worksheet)
    assert all(r["Ratio"] == 0.5 for r in p.worksheet)                      # chained derived response
    for text, why in (("[Ratio] + 1", "döngü"), ("[Nope]", "bir faktör veya yanıt değil")):
        settle(app)
        grid.table.item(0, 8).setText(text)
        settle(app)
        assert win.messages[-1][0] == "Formül kullanılamaz" and why in win.messages[-1][1]
        assert "formula" not in p.responses[0]
    settle(app)
    grid.table.item(1, 8).setText("")                                         # cleared: measured again
    settle(app)
    assert "formula" not in p.responses[1] and p.responses[1]["derived"] is False
    assert p.worksheet[0]["Impurity"] == p.worksheet[0]["Yield"] * 2       # last values kept
    grid.table.item(0, 0).setText("Verim")                                   # rename reaches the formula
    settle(app)
    assert p.responses[2]["formula"] == "[Verim] / [Impurity]"


def test_per_response_exclusion_toggle_is_visible_in_one_column_only(win, app):
    ws = _ratio_window(win, app)
    c_y, c_i = ws.columns.index("Yield"), ws.columns.index("Impurity")
    sm = ws.table.selectionModel()
    sm.select(ws.model.index(2, c_y), QItemSelectionModel.ClearAndSelect)
    assert ws.exclude_action in ws.table.actions() and ws.exclude_action.shortcut().toString() == "Ctrl+H"
    ws.exclude_action.trigger()                                                 # right-click menu / Ctrl+H
    assert ws.rows[2]["excluded_for"] == ["Yield"]
    y_cell, i_cell = ws.table.item(2, c_y), ws.table.item(2, c_i)
    assert y_cell.background().color().name() == theme.color("excluded")
    assert ws.model.data(y_cell.index, Qt.FontRole).strikeOut()
    assert i_cell.background().style() == Qt.NoBrush and ws.model.data(i_cell.index, Qt.FontRole) is None
    assert "yalnızca &#x27;Yield&#x27; yanıtının" in y_cell.toolTip()   # plain text (escaped name)
    assert "Yalnızca bir yanıttan hariç değer: 1" in ws.info.text()
    fits = engine.fit_all(win.project)
    assert len(fits["Yield"].observed) == 16 and len(fits["Impurity"].observed) == 17
    assert ws.toggle_excluded_for() and "excluded_for" not in ws.rows[2]        # toggled back
    assert win.undo() and ws.rows[2]["excluded_for"] == ["Yield"]
    sm.select(ws.model.index(2, ws.columns.index("Temperature")), QItemSelectionModel.ClearAndSelect)
    assert not ws.toggle_excluded_for() and win.messages[-1][0] == "Yanıttan hariç tut"


def test_projects_without_the_new_fields_look_as_before(win, app):
    win.set_project(engine.example_project(), None)
    win.go_to(WORKSHEET)
    settle(app)
    ws = win.current_page()
    assert not any(ws.table.horizontalHeaderItem(c).text().startswith("= ") for c in range(ws.table.columnCount()))
    for c in range(ws.table.columnCount()):
        idx = ws.model.index(0, c)
        assert ws.model.data(idx, Qt.FontRole) is None
        if ws.columns[c] != "include":
            assert ws.table.item(0, c).background().style() == Qt.NoBrush
    assert "Yalnızca bir yanıttan" not in ws.info.text()
