"""Sweet-spot held values are part of the project (``optimizer["held"]``, saved since 1.6):
type check, migration from older files, undo, renames and removal. Synthetic projects."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402

from gui_support import dispose  # noqa: E402
from test_gui_sweet_spot import known_project  # noqa: E402
from doe_gui import engine  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.grids import apply_factor_items  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage  # noqa: E402
from doe_gui.project import MAX_HELD_TEXT, Project, ProjectError  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return make_app()


def _window(tmp_path, name="s.ini"):
    return MainWindow(settings=QSettings(str(tmp_path / name), QSettings.IniFormat), interactive=False)


def _sweet_page(win):
    win.set_fits(engine.fit_all(win.project))
    win.go_to(5)
    page = win.page(OptimizePage)
    page.c_x.setCurrentText("A")
    page.c_y.setCurrentText("B")
    page.draw_sweet_spot()
    return page


def test_held_value_is_saved_loaded_and_undone(app, tmp_path):
    win = _window(tmp_path)
    try:
        win.set_project(known_project(), None)
        page = _sweet_page(win)
        assert page.held_table.item(0, 0).data(0x0100) == "C"        # Qt.UserRole
        page.held_table.item(0, 1).setText("0,5")
        assert win.project.optimizer["held"] == {"C": "0,5"} and win.dirty
        assert win.undo_stack[-1][0] == "sabit tutulan değer"
        assert "C = 0.5" in page.sweet_note.text()
        path = tmp_path / "h.doeproj"
        win.project.save(path)
        win.undo()
        assert win.project.optimizer["held"] == {} and page.held_table.item(0, 1).text() == ""
    finally:
        dispose(win)
    win = _window(tmp_path, "t.ini")
    try:
        win.set_project(Project.load(path), path)
        page = _sweet_page(win)
        assert page.held == {"C": "0,5"} and page.held_table.item(0, 1).text() == "0,5"
        assert "C = 0.5" in page.sweet_note.text()
        page.held_table.item(0, 1).setText("")                        # emptied: back to the optimum
        assert win.project.optimizer["held"] == {}
    finally:
        dispose(win)


def test_older_file_without_held_loads_with_none():
    d = known_project().to_dict()
    d["format_version"] = 4
    del d["optimizer"]["held"]
    assert Project.from_dict(d).optimizer["held"] == {}


@pytest.mark.parametrize("held, text", [(["C"], "'held' bir nesne"), ({"C": 0.5}, "metin olmalı"),
                                        ({"C": "1" * (MAX_HELD_TEXT + 1)}, "karakterden uzun")])
def test_held_type_check(held, text):
    d = known_project().to_dict()
    d["optimizer"]["held"] = held
    with pytest.raises(ProjectError, match=text):
        Project.from_dict(d)


def test_held_of_unknown_factor_or_empty_is_dropped_on_load():
    d = known_project().to_dict()
    d["optimizer"]["held"] = {"C": "0.25", "Gone": "1", "B": "  "}
    assert Project.from_dict(d).optimizer["held"] == {"C": "0.25"}


def test_held_follows_factor_rename_and_removal():
    p = known_project()
    p.optimizer["held"] = {"C": "0.25", "B": "-0.5"}
    items = [dict(f) for f in p.factors]
    items[2]["name"] = "Cee"
    apply_factor_items(p, items, {"C": "Cee"})
    assert p.optimizer["held"] == {"Cee": "0.25", "B": "-0.5"}
    apply_factor_items(p, [dict(f) for f in p.factors if f["name"] != "B"], {})
    assert p.optimizer["held"] == {"Cee": "0.25"}
