"""Undo/redo (Ctrl+Z / Ctrl+Y): worksheet edits, paste, import, factor/response tables."""

import copy
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QGuiApplication, QKeySequence  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.factors_page import FactorsPage, ResponsesPage  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    yield w
    dispose(w)


def _ws(win):
    return copy.deepcopy(win.project.worksheet)


def test_shortcuts_are_ctrl_z_and_ctrl_y(win):
    assert win.undo_action.shortcut() == QKeySequence(QKeySequence.Undo)
    assert QKeySequence("Ctrl+Y") in win.redo_action.shortcuts()
    assert not win.undo_action.isEnabled() and not win.redo_action.isEnabled()


def test_undo_restores_exact_worksheet_after_edit_paste_import(win, tmp_path, app):
    assert win.open_example()
    win.go_to(3)
    page = win.page(WorksheetPage)
    col = page.columns.index("Yield")
    s0 = _ws(win)
    page.table.item(0, col).setText("123,5")  # cell edit
    app.processEvents()
    s1 = _ws(win)
    assert s1 != s0
    page.table.setCurrentCell(1, col)
    QGuiApplication.clipboard().setText("1\t2\n3\t4\n")
    page.paste()
    s2 = _ws(win)
    assert s2 != s1
    page.export_file(str(tmp_path / "t.csv"))
    for r in win.project.worksheet:
        r["Yield"] = None  # make the import observable
    win.mark_dirty()
    s3 = _ws(win)
    page.import_file(str(tmp_path / "t.csv"))
    s4 = _ws(win)
    assert s4 == s2 and s4 != s3
    assert win.undo_action.isEnabled() and "içe aktarma" in win.undo_action.text()

    win.undo_action.trigger()
    assert _ws(win) == s3
    assert win.undo()
    assert _ws(win) == s2  # even an unnamed change (followed by mark_dirty) is its own step
    assert win.undo()
    assert _ws(win) == s1
    assert win.undo()
    assert _ws(win) == s0
    assert not win.undo()  # nothing left
    # redo walks forward again
    assert win.redo()
    assert _ws(win) == s1
    win.redo_action.trigger()
    assert _ws(win) == s2
    assert win.redo() and win.redo()
    assert _ws(win) == s4
    # the table shows the restored values
    app.processEvents()
    assert page.table.item(0, col).text() == "123.5"
    # a new edit clears the redo history
    win.undo()
    page.table.item(2, col).setText("7")
    assert not win.redo_stack and not win.redo_action.isEnabled()


def test_undo_factor_and_response_table_edits(win):
    assert win.open_example()
    win.go_to(1)
    fp = win.page(FactorsPage)
    before = copy.deepcopy(win.project.factors)
    ws_before = _ws(win)
    fp.table.item(0, 0).setText("Sıcaklık")  # rename also renames the worksheet column
    assert win.project.factor_names[0] == "Sıcaklık"
    fp.add_row()
    assert len(win.project.factors) == 4
    assert win.undo() and len(win.project.factors) == 3
    assert win.undo()
    assert win.project.factors == before and _ws(win) == ws_before
    assert fp.table.item(0, 0).text() == "Temperature"
    win.go_to(2)
    rp = win.page(ResponsesPage)
    rp.add_row()
    assert win.project.response_names[-1] == "Yanıt3"
    assert win.undo() and win.project.response_names == ["Yield", "Impurity"]
    assert all("Yanıt3" not in r for r in win.project.worksheet)


def test_undo_never_reverts_edits_outside_its_step(win, app):
    """[C1] Ctrl+Z after cell edit -> fit -> rename -> goal weight must undo only the weight,
    then only the name, then only the cell; never several edits at once (reviewer repro)."""
    from PySide6.QtTest import QTest

    from doe_gui.pages.analysis_page import AnalysisPage
    from doe_gui.pages.optimize_page import OptimizePage
    from doe_gui.pages.notes_page import NotesPage

    assert win.open_example()
    name0 = win.project.name
    win.go_to(3)
    ws = win.page(WorksheetPage)
    col = ws.columns.index("Yield")
    cell0 = ws.rows[0]["Yield"]
    ws.table.item(0, col).setText("55")
    app.processEvents()
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    assert win.tasks.wait(300) and win.fits is not None
    win.go_to(6)
    pp = win.page(NotesPage)
    pp.name_edit.selectAll()
    QTest.keyClicks(pp.name_edit, "Deneme")  # six keystrokes, one undo step
    assert win.project.name == "Deneme"
    win.go_to(5)
    op = win.page(OptimizePage)
    op.goal_table.item(0, 5).setText("7")
    assert win.project.goals["Yield"]["weight"] == 7
    fits = win.fits
    labels = [label for label, _ in win.undo_stack]
    assert labels[-3:] == ["hücre düzenleme", "proje adı", "yanıt hedefi"]

    assert win.undo()  # 1: the goal weight only
    assert win.project.goals["Yield"]["weight"] == 1
    assert win.project.name == "Deneme" and ws.rows[0]["Yield"] == 55.0
    assert win.fits is fits  # a goal change does not touch the model
    assert win.undo()  # 2: the whole name typed, nothing else
    assert win.project.name == name0 and ws.rows[0]["Yield"] == 55.0
    assert pp.name_edit.text() == name0
    assert win.undo()  # 3: the cell; the data changed -> fits and optimum are cleared (N2)
    assert sorted(win.project.worksheet, key=lambda r: r["std_order"])[0]["Yield"] == cell0
    assert win.fits is None and win.opt_result is None
    assert win.redo() and win.redo() and win.redo()
    assert win.project.name == "Deneme" and win.project.goals["Yield"]["weight"] == 7


def test_new_project_clears_history(win):
    assert win.open_example()
    win.go_to(1)
    win.page(FactorsPage).add_row()
    assert win.undo_stack
    win.new_project()
    assert not win.undo_stack and not win.undo()
