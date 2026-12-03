"""Level edits of a qualitative factor (G3 item 1, not done in 888781d).

Renaming a level in the factor grid (Faktörler window, design wizard) renames the worksheet
cells and the optimiser's fixed level in the same undo step (``grids.level_edit``): a new text in an old
level's slot renames that level, and a text in both lists keeps its runs, so a reorder moves no
run and only changes the reference (first) level. A level written twice
is refused and changes nothing. A removed level's cells keep their text and are named in a note;
its fixed value is cleared. The Optimizasyon page's held level follows too."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui import engine  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.grids import apply_factor_items, level_edit  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402

LEVELS = ["A", "B", "C"]


def qual_project():
    """The example with Catalyst qualitative (A, B, C), its runs cycling through the levels."""
    p = engine.example_project()
    engine.simulate_example_responses(p)
    p.factors[2] = {"name": "Catalyst", "unit": "", "kind": "categorical", "levels": list(LEVELS)}
    for i, r in enumerate(p.worksheet):
        r["Catalyst"] = LEVELS[i % 3]
    p.optimizer["limits"] = {"Catalyst": {"fixed": "B"}, "Time": {"lower": 20, "upper": 40}}
    return p


def column(p, name="Catalyst"):
    return [r.get(name) for r in p.worksheet]


def edited(p, levels, name="Catalyst"):
    items = [dict(f) for f in p.factors]
    items[2] = {**items[2], "levels": list(levels), "name": name}
    return items


def cat(levels):
    return {"name": "Catalyst", "kind": "categorical", "levels": levels}


# --- level_edit: what an edited list means ---------------------------------------------------
@pytest.mark.parametrize("new, renames, removed", [
    (["A", "X", "C"], {"B": "X"}, []),                       # a new text in B's slot
    (["X", "Y", "C"], {"A": "X", "B": "Y"}, []),             # two at once
    (["B", "A", "C"], {}, []),                                # reorder: no run moves
    (["C", "A", "B"], {}, []),                                # rotation: no run moves
    (["B", "A", "C", "D"], {}, []),                           # reorder + a new level
    (["A", "C"], {}, ["B"]),                                  # deletion (middle)
    (["A", "B", "N", "C"], {}, []),                           # insertion
    (["A", "X"], {"B": "X"}, ["C"]),                          # rename + tail removed
    (["B", "C", "D"], {}, ["A"]),                             # A deleted, D added: B and C keep their runs
    ([" A ", "B", "C"], {}, []),                              # spaces are no edit
])
def test_level_edit(new, renames, removed):
    assert level_edit(cat(LEVELS), cat(new)) == (renames, removed)


def test_level_edit_keeps_a_text_that_stays_a_level():
    # QA3 D4: '40, 60, 80' -> '40, 80, 100' removes 60 and adds 100; the 80 runs stay 80
    assert level_edit(cat(["40", "60", "80"]), cat(["40", "80", "100"])) == ({}, ["60"])


def test_level_edit_ignores_a_kind_switch_and_repeated_levels():
    assert level_edit({"name": "Catalyst", "kind": "continuous", "low": 1, "high": 3}, cat(LEVELS)) == ({}, [])
    assert level_edit(cat(LEVELS), cat(["A", "C", "C"])) == ({}, [])


# --- apply_factor_items ----------------------------------------------------------------------
def test_rename_level_renames_cells_and_fixed_level():
    p = qual_project()
    before = column(p)
    notes = apply_factor_items(p, edited(p, ["A", "Beta", "C"]), {})
    assert column(p) == [{"B": "Beta"}.get(v, v) for v in before]
    assert p.optimizer["limits"]["Catalyst"] == {"fixed": "Beta"}
    assert any("B → Beta" in n and f"{before.count('B')} hücre" in n for n in notes)
    assert not any("hiçbir seviyeye uymuyor" in n for n in notes)
    engine.fit_all(p)   # the renamed cells are levels: the fit takes them


def level_effects(p, name="Catalyst"):
    """{level text: fitted effect} of the qualitative factor's main effect (sum-to-zero coding:
    the reference level's effect is minus the sum of the others)."""
    m = engine.fit_all(p)["Yield"].model
    eff = {c["term"][len(name) + 1:-1]: c["coef"] for c in m.coefficients
           if c["term"].startswith(name + "[") and "*" not in c["term"]}
    levels = [f for f in p.factors if f["name"] == name][0]["levels"]
    for c in m.coefficients:
        if c["term"] == name:                 # 2 levels: one -1/+1 column, +1 = second level
            eff[levels[1]] = c["coef"]
    eff.setdefault(levels[0], -sum(eff.values()))
    return eff


@pytest.mark.parametrize("old, new", [
    (["Water", "EtOH", "MeCN"], ["EtOH", "Water", "MeCN"]),
    (["Water", "EtOH", "MeCN"], ["EtOH", "Water", "MeCN", "DMSO"]),
    (["Low", "High"], ["High", "Low"]),
])
def test_reorder_keeps_every_cell_and_changes_the_reference(old, new):
    """Review G3 C1: a reorder never moves measured runs to another level; it only changes the
    reference level (the way to choose it, as on main before this group). Each level text keeps its fitted
    effect, whatever the order and whatever else the same edit adds."""
    p = qual_project()
    p.factors[2]["levels"] = list(old)
    for i, r in enumerate(p.worksheet):
        r["Catalyst"] = old[i % len(old)]
    p.optimizer["limits"]["Catalyst"] = {"fixed": old[0]}
    before, effects = column(p), level_effects(p)
    notes = apply_factor_items(p, edited(p, new), {})
    assert column(p) == before and notes == []
    assert p.optimizer["limits"]["Catalyst"] == {"fixed": old[0]}
    assert p.factors[2]["levels"][0] == new[0] != old[0]          # the reference level changed
    if len(new) > len(old):
        return   # DMSO has no runs yet: no model can be fitted, the cells are what counts
    if len(old) > 2:   # the fit's reference row (ba351d3) is the new first level
        assert [r["level"] for r in engine.fit_all(p)["Yield"].model.reference_coefficients] == [new[0]]
    after = level_effects(p)
    for lv in old:
        assert after[lv] == pytest.approx(effects[lv], abs=1e-9)


def test_rename_factor_and_level_at_once():
    p = qual_project()
    before = column(p)
    apply_factor_items(p, edited(p, ["A", "B", "Z"], name="Kat"), {"Catalyst": "Kat"})
    assert column(p, "Kat") == [{"C": "Z"}.get(v, v) for v in before]
    assert p.optimizer["limits"]["Kat"] == {"fixed": "B"}


def test_removed_level_keeps_its_cells_and_names_them():
    p = qual_project()
    before = column(p)
    notes = apply_factor_items(p, edited(p, ["A", "C"]), {})
    assert column(p) == before                          # no run data lost
    assert "fixed" not in p.optimizer["limits"]["Catalyst"]
    assert any("'Catalyst'" in n and "hiçbir seviyeye uymuyor: B" in n for n in notes)


def test_no_note_without_runs():
    p = qual_project()
    p.worksheet = []
    assert apply_factor_items(p, edited(p, ["X", "B", "C"]), {}) == []


# --- through the windows ---------------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.set_project(qual_project(), None)
    yield w
    dispose(w)


def settle(app, n=4):
    for _ in range(n):
        app.processEvents()


def set_levels(win, app, text):
    win.go_to(1)
    g = win.current_page().grid
    g.table.item(2, 4).setText(text)
    settle(app)
    return g


def test_factor_window_rename_is_one_undo_step(win, app):
    p = win.project
    before, undo = column(p), len(win.undo_stack)
    set_levels(win, app, "A, Beta, C")
    assert win.project.factors[2]["levels"] == ["A", "Beta", "C"]
    assert column(win.project) == [{"B": "Beta"}.get(v, v) for v in before]
    assert len(win.undo_stack) == undo + 1
    assert win.messages[-1][0] == "Faktör değişikliği" and "B → Beta" in win.messages[-1][1]
    # the worksheet window shows the new text in every former 'B' cell
    win.go_to(3)
    ws = win.page(WorksheetPage)
    c = ws.columns.index("Catalyst")
    shown = [ws.table.model().index(i, c).data() for i in range(len(before))]
    assert "B" not in shown and shown.count("Beta") == before.count("B")
    win.undo()
    assert win.project.factors[2]["levels"] == LEVELS and column(win.project) == before
    assert win.project.optimizer["limits"]["Catalyst"] == {"fixed": "B"}


def test_factor_window_refuses_a_level_written_twice(win, app):
    before = column(win.project)
    g = set_levels(win, app, "A, C, C")                 # B renamed to the taken C
    assert win.messages[-1][0] == "Geçersiz değer" and "birbirinden farklı" in win.messages[-1][1]
    assert win.project.factors[2]["levels"] == LEVELS and column(win.project) == before
    assert win.project.optimizer["limits"]["Catalyst"] == {"fixed": "B"}
    assert g.table.item(2, 4).text() == "A, B, C"       # the cell shows the old levels again


def test_wizard_rename_carries_cells_and_fixed_level(win, app):
    wiz = win.open_wizard()
    g = wiz.factors
    g.refresh()
    g.table.item(2, 4).setText("A, Bee, C")
    settle(app)
    assert wiz.project.factors[2]["levels"] == ["A", "Bee", "C"]
    assert column(wiz.project) == [{"B": "Bee"}.get(v, v) for v in column(win.project)]
    assert wiz.project.optimizer["limits"]["Catalyst"] == {"fixed": "Bee"}
    assert win.project.optimizer["limits"]["Catalyst"] == {"fixed": "B"}   # the open project waits for Bitir


def test_held_level_follows_rename_and_undo(win, app):
    win.go_to(5)
    page = win.page(OptimizePage)
    page.refresh()
    page.held["Catalyst"] = "C"
    win.mark_dirty(invalidate=False)                    # held values live in the project (1.6): own step
    set_levels(win, app, "A, B, Ce")
    page.refresh()
    assert page.held["Catalyst"] == "Ce"
    win.undo()
    page.refresh()
    assert page.held["Catalyst"] == "C"
    set_levels(win, app, "A, B")                        # C removed: the held level goes
    page.refresh()
    assert "Catalyst" not in page.held
