"""QA cycle 4 regressions (synthetic projects only).

* D1: an emptied (or blank) factor/response name is refused with a Turkish reason and the cell
  shows the old name again; no worksheet value, limit, model term or constraint coefficient is
  lost; ``sync_worksheet_columns`` drops only the columns of removed items.
* D7: the Turkish worksheet headers are reserved names (case and Turkish letters folded); a
  project's own export imports again; import never drops a column silently.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui import engine, tabular  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.grids import apply_factor_items, name_problem  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402
from doe_gui.project import Project, ProjectError, header_key, reserved_name  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    p = engine.example_project()
    engine.simulate_example_responses(p)
    w.set_project(p, None)
    yield w
    dispose(w)


def settle(app, n=4):
    for _ in range(n):
        app.processEvents()


def column(p, name):
    return [r.get(name) for r in p.worksheet]


# --- D1: an emptied name ---------------------------------------------------------------------
@pytest.mark.parametrize("page, row, name", [(1, 2, "Catalyst"), (2, 0, "Yield")])
@pytest.mark.parametrize("blank", ["", "   "])
def test_emptied_name_is_refused_and_keeps_every_value(win, app, page, row, name, blank):
    p = win.project
    p.optimizer.setdefault("limits", {})["Catalyst"] = {"lower": 1.5, "upper": 2.5}
    p.fit["models"] = {"Yield": ["1", "Catalyst", "Time*Catalyst"]}
    before = column(p, name)
    win.go_to(page)
    g = win.current_page().grid
    g.table.item(row, 0).setText(blank)
    settle(app)
    assert win.messages[-1][0] == "Ad kullanılamaz" and "boş bırakılamaz" in win.messages[-1][1]
    assert g.table.item(row, 0).text() == name            # the cell shows the old name again
    names = p.factor_names if page == 1 else p.response_names
    assert name in names and column(p, name) == before
    assert p.optimizer["limits"]["Catalyst"] == {"lower": 1.5, "upper": 2.5}
    assert p.fit["models"]["Yield"] == ["1", "Catalyst", "Time*Catalyst"]
    g.table.item(row, 0).setText(name)                   # typing the name again changes nothing
    settle(app)
    assert column(p, name) == before


def test_name_problem_refuses_an_emptied_name_only_for_an_existing_item():
    old = [{"name": "A"}, {"name": "B"}]
    assert "boş" in name_problem(old, [{"name": " "}, {"name": "B"}], [], "faktör")
    assert name_problem([{"name": ""}], [{"name": ""}], [], "faktör") is None   # already empty: validation says it


def test_sync_worksheet_columns_drops_only_removed_or_empty_columns():
    p = engine.example_project()
    engine.simulate_example_responses(p)
    yields = column(p, "Yield")
    for r in p.worksheet:
        r["Orphan"] = None
    p.responses = [x for x in p.responses if x["name"] != "Yield"]   # forgotten by a rename path
    p.sync_worksheet_columns()
    assert column(p, "Yield") == yields and all("Orphan" not in r for r in p.worksheet)
    p.sync_worksheet_columns({"Yield"})                               # removed on purpose
    assert all("Yield" not in r for r in p.worksheet)


def test_removing_a_factor_still_drops_its_column():
    p = engine.example_project()
    items = [dict(f) for f in p.factors[:2]]
    apply_factor_items(p, items, {})
    assert all("Catalyst" not in r for r in p.worksheet)


# --- D7: Turkish headers are reserved --------------------------------------------------------
@pytest.mark.parametrize("name", ["Tür", "TÜR", "Dahil", "DAHİL", "dahil/hariç", "Deney No", "Deney  Adı",
                                  "DENEY ADI", "Çalışma Sırası", "ÇALIŞMA SIRASI", "calisma sirasi", "Std No",
                                  "run_order", "Include"])
def test_turkish_headers_are_reserved(name):
    assert reserved_name(name)
    old = [{"name": "A"}, {"name": "B"}]
    assert "ayrılmış" in name_problem(old, [{"name": "A"}, {"name": name}], [], "faktör")


@pytest.mark.parametrize("factor, response", [("Tür", "Dahil"), ("TÜR", "Deney Adi"), ("Tur", "Std No")])
def test_old_project_with_a_turkish_header_name_still_works(win, tmp_path, factor, response):
    """Review C2: the rule is for new names only. A project saved before it, with a factor and a
    response named like Turkish headers, loads, validates, fits, and its own export imports again
    (import matches the project's names before the headers)."""
    import json

    p = engine.example_project()
    engine.simulate_example_responses(p)
    d = p.to_dict()
    d["factors"][0]["name"], d["responses"][0]["name"] = factor, response
    for r in d["worksheet"]:
        r[factor], r[response] = r.pop("Temperature"), r.pop("Yield")
    d["goals"] = {}
    path = tmp_path / "eski.doeproj"
    path.write_text(json.dumps(d), encoding="utf-8")
    assert win.open_project(str(path), ask=False)
    q = win.project
    assert q.validate_factors() == [] and q.validate_responses() == []
    assert response in engine.fit_all(q)
    before = [(r[factor], r[response]) for r in sorted(q.worksheet, key=lambda r: r["std_order"])]
    ws = win.page(WorksheetPage)
    for ext in ("xlsx", "csv"):
        out = str(tmp_path / f"t.{ext}")
        ws.export_file(out)
        n = len(win.messages)
        ws.import_file(out)
        assert [m[0] for m in win.messages[n:]] == ["Onay"]
        assert [(r[factor], r[response]) for r in sorted(q.worksheet, key=lambda r: r["std_order"])] == before


def test_ordinary_names_are_not_reserved():
    assert not any(reserved_name(n) for n in ("Hariç", "Sıcaklık", "Deney", "Tür2", "Yield"))
    assert header_key("Deney No") == "std_order" and header_key("tür") == "run_type"


@pytest.mark.parametrize("name", ["Tür", "Dahil", "Deney Adı", "Çalışma Sırası", "std no"])
def test_factor_and_response_cannot_take_a_turkish_header(win, app, name):
    win.go_to(1)
    g = win.current_page().grid
    g.table.item(2, 0).setText(name)
    settle(app)
    assert win.project.factor_names[2] == "Catalyst" and win.messages[-1][0] == "Ad kullanılamaz"
    win.go_to(2)
    g = win.current_page().grid
    g.table.item(0, 0).setText(name)
    settle(app)
    assert win.project.response_names[0] == "Yield" and win.messages[-1][0] == "Ad kullanılamaz"


@pytest.mark.parametrize("ext", ["xlsx", "csv"])
def test_own_export_imports_again(win, tmp_path, ext):
    ws = win.page(WorksheetPage)
    before = [dict(r) for r in win.project.worksheet]
    path = str(tmp_path / f"t.{ext}")
    ws.export_file(path)
    ws.import_file(path)
    assert [m[0] for m in win.messages] == ["Onay"]
    got = sorted(win.project.worksheet, key=lambda r: r["std_order"])
    want = sorted(before, key=lambda r: r["std_order"])
    for a, b in zip(got, want):
        assert {k: a[k] for k in ("Temperature", "Time", "Catalyst", "Yield", "Impurity")} == \
               {k: b[k] for k in ("Temperature", "Time", "Catalyst", "Yield", "Impurity")}


def test_import_lists_unmatched_and_missing_columns_and_refuses_duplicates(win, tmp_path):
    p = engine.example_project()
    head = ["Temperature", "Time", "Catalyst", "Yield", "Notlar", "", "Boş"]
    table = [head, [50, 20, 1.5, 3.0, "iyi", "x", None], [60, 30, 2.5, 4.0, None, None, None]]
    notes = []
    assert tabular.import_table(p, table, notes) == 2
    assert "Notlar" in notes[0] and "7. sütun" not in notes[0] and "6. sütun" in notes[0] and "Boş" not in notes[0]
    assert "Impurity" in notes[1]
    with pytest.raises(ProjectError, match="aynı sütunu"):
        tabular.import_table(p, [["Temperature", "Time", "Catalyst", "Deney No", "std_order"], [50, 20, 1.5, 1, 1]])
    ws = win.page(WorksheetPage)
    path = tmp_path / "n.csv"
    path.write_text("Temperature,Time,Catalyst,Yield,Notlar\n50,20,1.5,3,iyi\n", encoding="utf-8")
    ws.import_file(str(path))
    assert win.messages[-1][0] == "İçe aktarma notu" and "Notlar" in win.messages[-1][1]


def test_turkish_header_case_variants_import(tmp_path):
    p = engine.example_project()
    table = [["DENEY NO", "ÇALIŞMA SIRASI", "DAHİL", "Temperature", "Time", "Catalyst"], [3, 7, 0, 50, 20, 1.5]]
    tabular.import_table(p, table)
    r = p.worksheet[0]
    assert (r["std_order"], r["run_order"], r["include"]) == (3, 7, False)
    assert isinstance(Project.from_dict(p.to_dict()), Project)


# --- D6 / D8: one level rule for the kind switch, typing, pasting and import ------------------
def test_match_level_known_cases():
    from doe_gui.project import match_level

    lv = ["1.5", "2.5", "A"]
    assert [match_level(lv, v) for v in ("1,5", "2.50", 2.5, " 2.5 ", "A", " A")] == ["1.5", "2.5", "2.5", "2.5", "A", "A"]
    assert [match_level(lv, v) for v in ("3", "a", "", None, True, 1.5000001)] == [None] * 6
    assert match_level(["1", "1.0"], 1.0) is None              # two levels equal 1: ambiguous
    assert match_level(["33.33333333"], 100 / 3) == "33.33333333"   # 10 digits name 100/3
    assert match_level(["33.33333333"], "33.33") is None


def test_nicel_to_nitel_maps_every_third_to_its_level(win, app):
    p = engine.example_project()
    p.factors[2]["low"], p.factors[2]["high"] = 0, 100
    values = [0.0, 100 / 3, 200 / 3, 100.0]
    for i, r in enumerate(p.worksheet):
        r["Catalyst"] = values[i % 4]
    win.set_project(p, None)
    win.go_to(1)
    settle(app)
    combo = win.current_page().grid.table.cellWidget(2, 3)
    combo.setCurrentIndex(combo.findData("categorical"))
    settle(app)
    f = win.project.factors[2]
    assert f["levels"] == ["0", "33.33333333", "66.66666667", "100"] and not win.messages
    assert [r["Catalyst"] for r in win.project.worksheet] == [f["levels"][i % 4] for i in range(len(p.worksheet))]


def test_switch_levels_use_full_precision_when_ten_digits_collide():
    from doe_gui.grids import switch_levels

    p = engine.example_project()
    for i, r in enumerate(p.worksheet):
        r["Catalyst"] = [1.0, 1.0 + 1e-12][i % 2]
    assert switch_levels(p, "Catalyst") == [repr(1.0), repr(1.0 + 1e-12)]


def test_typed_and_pasted_numeric_level_variants_are_accepted(win, app):
    from PySide6.QtGui import QGuiApplication

    p = win.project
    p.factors[2] = {"name": "Catalyst", "abbr": "C", "unit": "", "kind": "categorical", "levels": ["1.5", "2.5"]}
    for i, r in enumerate(p.worksheet):
        r["Catalyst"] = ["1.5", "2.5"][i % 2]
    win.refresh_all()
    ws = win.page(WorksheetPage)
    c = ws.columns.index("Catalyst")
    ws.edit_cell(0, c, "2,5")
    assert ws.rows[0]["Catalyst"] == "2.5" and not win.messages
    QGuiApplication.clipboard().setText("2,5\n2.50\n1,50\n")
    ws.table.setCurrentCell(2, c)
    ws.paste()
    assert [ws.rows[i]["Catalyst"] for i in (2, 3, 4)] == ["2.5", "2.5", "1.5"] and not win.messages
    ws.edit_cell(5, c, "3")
    assert win.messages[-1][0] == "Geçersiz değer" and ws.rows[5]["Catalyst"] == "2.5"
    imported = tabular._level(p.factors[2], "2,50", "2,50", 1)
    assert imported == "2.5"


# --- D4 / D5 / D11 / D12: worksheet clipboard, undo position, no-op edits, Deney Adı ----------
def _ws(win, app):
    win.go_to(3)
    settle(app)
    return win.page(WorksheetPage)


def test_copy_is_full_precision_and_paste_back_is_bit_identical(win, app):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtTest import QTest

    p = win.project
    p.responses[1]["derived"] = True                 # shown with 4 significant digits
    for r in p.worksheet:
        r["Impurity"] = r["Yield"] / 7.0
    win.set_project(p, None)
    ws = _ws(win, app)
    t, c = ws.table, ws.columns.index("Impurity")
    before = [r["Impurity"] for r in ws.rows]
    assert ws.model.text(0, c) != repr(before[0])     # the display is rounded
    t.setFocus()
    t.selectColumn(c)
    QTest.keyClick(t, Qt.Key_C, Qt.ControlModifier)
    assert QGuiApplication.clipboard().text().split("\n") == [repr(v) for v in before]
    n_undo = len(win.undo_stack)
    t.setCurrentIndex(t.model().index(0, c))
    QTest.keyClick(t, Qt.Key_V, Qt.ControlModifier)
    assert [r["Impurity"] for r in ws.rows] == before and len(win.undo_stack) == n_undo
    assert ws.copy_text(0, ws.columns.index("std_order")) == ws.model.text(0, ws.columns.index("std_order"))


def test_undo_and_redo_keep_current_cell_and_selection(win, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    ws = _ws(win, app)
    t, c = ws.table, ws.columns.index("Yield")
    t.setFocus()
    t.setCurrentCell(5, c)
    QTest.keyClick(t, Qt.Key_Delete)
    assert ws.rows[5]["Yield"] is None
    for step in (win.undo, win.redo, win.undo):
        step()
        settle(app)
        assert (t.currentRow(), t.currentColumn()) == (5, c)
        assert t.selected_cells() == [(5, c)]
    ws.edit_cell(t.currentRow(), t.currentColumn(), "42")
    assert ws.rows[5]["Yield"] == 42.0


def test_selection_is_clamped_when_rows_go_away(win, app):
    ws = _ws(win, app)
    t = ws.table
    n = len(ws.rows)
    t.setCurrentCell(n - 1, 5)
    win.project.worksheet = win.project.worksheet[:3]
    win.refresh_all()
    assert (t.currentRow(), t.currentColumn()) == (2, 5)


@pytest.mark.parametrize("action", ["delete_empty", "refused_value", "delete_read_only"])
def test_noop_worksheet_actions_keep_fits_saved_state_and_undo(win, app, action):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    p = win.project
    for r in p.worksheet:
        if r["std_order"] == 4:
            r["Impurity"] = None
    win.set_project(p, None)
    win.fits = engine.fit_all(win.project)
    win.dirty = False
    ws = _ws(win, app)
    n_undo = len(win.undo_stack)
    if action == "delete_empty":
        ws.table.setCurrentCell(3, ws.columns.index("Impurity"))
        QTest.keyClick(ws.table, Qt.Key_Delete)
    elif action == "refused_value":
        ws.edit_cell(2, ws.columns.index("Yield"), "abc")
        assert win.messages[-1][0] == "Geçersiz değer"
    else:
        ws.table.setCurrentCell(3, 0)
        QTest.keyClick(ws.table, Qt.Key_Delete)
    assert win.fits is not None and not win.dirty and len(win.undo_stack) == n_undo


def test_a_real_edit_still_clears_fits_and_marks_unsaved(win, app):
    win.fits = engine.fit_all(win.project)
    win.dirty = False
    ws = _ws(win, app)
    ws.edit_cell(2, ws.columns.index("Yield"), "1,25")
    assert win.fits is None and win.dirty and win.undo_stack[-1][0] == "hücre düzenleme"


def test_delete_clears_a_deney_adi_cell_in_one_undo_step(win, app):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    ws = _ws(win, app)
    c = ws.columns.index("exp_name")
    name = ws.rows[1]["exp_name"]
    assert name
    ws.table.setCurrentCell(1, c)
    QTest.keyClick(ws.table, Qt.Key_Backspace)
    assert ws.rows[1]["exp_name"] == "" and win.undo_stack[-1][0] == "hücreleri temizleme"
    win.undo()
    assert ws.rows[1]["exp_name"] == name


# --- D9: Monte Carlo distribution of a qualitative factor -------------------------------------
def test_qualitative_factor_offers_only_the_fixed_distribution(win, app):
    from doe_gui.pages.optimize_page import QUAL_DIST_REASON, OptimizePage

    p = win.project
    p.optimizer["monte_carlo"]["distributions"] = {"Catalyst": {"type": "normal", "sd": 0.1},
                                                   "Time": {"type": "normal", "sd": 0.5}}
    win.set_project(p, None)
    win.go_to(1)
    settle(app)
    combo = win.current_page().grid.table.cellWidget(2, 3)
    combo.setCurrentIndex(combo.findData("categorical"))       # Nicel -> Nitel
    settle(app)
    assert "Catalyst" not in win.project.optimizer["monte_carlo"]["distributions"]
    assert "Time" in win.project.optimizer["monte_carlo"]["distributions"]
    win.go_to(5)
    settle(app)
    t = win.page(OptimizePage).factor_table
    cb = t.cellWidget(2, 4)
    assert [cb.itemData(i) for i in range(cb.count())] == ["fixed"] and not cb.isEnabled()
    assert "Nitel" in cb.toolTip() and QUAL_DIST_REASON[:20] in cb.toolTip()
    from PySide6.QtCore import Qt

    assert not (t.item(2, 5).flags() & Qt.ItemIsEditable)
    tb = t.cellWidget(1, 4)                                     # a quantitative factor keeps the choice
    assert tb.isEnabled() and tb.count() == 4 and tb.currentData() == "normal"


def test_engine_refusal_of_a_qualitative_distribution_is_turkish_only():
    from doe.optimize.montecarlo import MonteCarloError
    from doe_gui.texts import error_message

    text = error_message(MonteCarloError("categorical factor Çözücü only supports a fixed distribution"))
    assert text.startswith("Nitel faktör 'Çözücü'") and "categorical" not in text and "Ayrıntı" not in text


# --- D10: the same .doeproj saved from two windows --------------------------------------------
@pytest.fixture
def two(app, tmp_path):
    ws = []
    for k in range(2):
        w = MainWindow(settings=QSettings(str(tmp_path / f"s{k}.ini"), QSettings.IniFormat), interactive=False)
        ws.append(w)
    p = engine.example_project()
    engine.simulate_example_responses(p)
    path = tmp_path / "ortak.doeproj"
    ws[0].set_project(p, None)
    assert ws[0].save_to(path)
    assert ws[1].open_project(str(path), ask=False)
    yield ws[0], ws[1], path
    for w in ws:
        dispose(w)


def _a_saves_then_b_edits(a, b):
    a.project.worksheet[0]["Yield"] = 11.0
    a.mark_dirty()
    assert a.save_project() and not a.messages      # its own file: no question
    b.project.notes = "B"
    b.mark_dirty()


@pytest.mark.parametrize("answer", ["cancel", "overwrite", "save_as"])
def test_second_window_is_asked_before_overwriting(two, tmp_path, monkeypatch, answer):
    from PySide6.QtWidgets import QFileDialog

    a, b, path = two
    _a_saves_then_b_edits(a, b)
    other = tmp_path / "kopya.doeproj"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kw: (str(other), ""))
    b.answers = [answer]
    saved = b.save_project()
    assert b.messages[-1][0] == "Soru" and "değiştirildi" in b.messages[-1][1]
    on_disk = Project.load(path)
    if answer == "cancel":
        assert not saved and b.dirty and on_disk.worksheet[0]["Yield"] == 11.0 and on_disk.notes != "B"
    elif answer == "overwrite":
        assert saved and not b.dirty and on_disk.notes == "B"
        b.messages.clear()
        b.project.notes = "B2"
        b.mark_dirty()
        assert b.save_project() and not b.messages   # its own save is not a change by someone else
    else:
        assert saved and b.path == other and Project.load(other).notes == "B"
        assert on_disk.worksheet[0]["Yield"] == 11.0 and on_disk.notes != "B"


def test_a_file_that_is_gone_is_saved_without_a_question(two):
    a, b, path = two
    path.unlink()
    b.project.notes = "B"
    b.mark_dirty()
    assert b.save_project() and not b.messages and Project.load(path).notes == "B"


# --- D2 / D3: big worksheets: chart labels, no redraw on save, report rows
def _fit_for(n):
    import numpy as np

    from doe.fit import fit_response
    from doe.terms import expand_model

    rng = np.random.default_rng(3)
    x = rng.uniform(-1, 1, (n, 2))
    y = 1 + x[:, 0] - 2 * x[:, 1] + rng.normal(0, 0.1, n)
    m = fit_response(x, y, expand_model("linear", 2), ["A", "B"])
    return engine.FitResult("Y", m, None, list(range(1, n + 1)), y.tolist(), (y - np.asarray(m.residuals)).tolist())


@pytest.mark.parametrize("n, labelled", [(50, 50), (51, 0), (2000, 0)])
def test_chart_points_are_labelled_only_when_few(app, n, labelled):
    from matplotlib.figure import Figure

    from doe_gui import charts

    fr = _fit_for(n)
    for func in (charts.observed_vs_predicted, charts.residual_normal_plot):
        fig = Figure()
        func(fig, fr, "Y")
        assert len(fig.axes[0].texts) == labelled


def test_save_does_not_redraw_and_refresh_keeps_drawn_charts(win, app, tmp_path, monkeypatch):
    from doe_gui import charts
    from doe_gui.pages.analysis_page import AnalysisPage

    win.go_to(4)
    ap = win.page(AnalysisPage)
    ap.run_fit()
    assert win.tasks.wait(120)
    settle(app)
    calls, rebuilt = [], []
    monkeypatch.setattr(charts.ChartCanvas, "plot", lambda self, *a, **k: calls.append(a[0].__name__))
    monkeypatch.setattr(AnalysisPage, "refresh", lambda self: rebuilt.append(1))
    assert win.save_to(tmp_path / "p.doeproj")
    assert rebuilt == [] and calls == []        # a save rebuilds no page
    monkeypatch.undo()
    monkeypatch.setattr(charts.ChartCanvas, "plot", lambda self, *a, **k: calls.append(a[0].__name__))
    win.refresh_all()
    assert calls == []                          # the same fits are on screen already
    win.set_fits(win.fits)                      # new results: drawn again
    assert "summary_of_fit" in calls


def test_report_shows_the_first_rows_of_a_long_worksheet():
    from doe_gui import report

    p = engine.example_project()
    base = p.worksheet[0]
    p.worksheet = [{**base, "std_order": i, "run_order": i, "exp_name": f"N{i}"} for i in range(1, report.REPORT_ROWS + 31)]
    html, _ = report.build_report(p, None, None, {})
    section = html.split("<h2>Çalışma tablosu</h2>")[1].split("<h2>")[0]
    assert section.count("<tr>") == report.REPORT_ROWS + 1          # header + the first rows
    assert f">N{report.REPORT_ROWS}<" in section and f">N{report.REPORT_ROWS + 1}<" not in section
    assert f"ilk {report.REPORT_ROWS} deneyi" in section and f"toplam {report.REPORT_ROWS + 30}" in section
    p.worksheet = p.worksheet[:5]
    assert "ilk " not in report.build_report(p, None, None, {})[0].split("<h2>Çalışma tablosu</h2>")[1].split("<h2>")[0]


def test_rows_around_a_loaded_reserved_name_can_be_deleted_added_and_reordered(win, app, tmp_path):
    """Review round 2: name_problem compared names by row, so after deleting the row above a
    loaded 'Tür' (or 'Dahil') the shifted existing name counted as new and was refused."""
    import json

    from doe_gui.grids import apply_response_items

    p = engine.example_project()
    engine.simulate_example_responses(p)
    d = p.to_dict()
    d["factors"][1]["name"], d["responses"][1]["name"] = "Tür", "Dahil"
    for r in d["worksheet"]:
        r["Tür"], r["Dahil"] = r.pop("Time"), r.pop("Impurity")
    d["goals"] = {}
    path = tmp_path / "eski.doeproj"
    path.write_text(json.dumps(d), encoding="utf-8")
    assert win.open_project(str(path), ask=False)
    q = win.project
    tur, dahil = column(q, "Tür"), column(q, "Dahil")
    for page, row in ((1, 0), (2, 0)):              # delete the row above, through the grid
        win.go_to(page)
        settle(app)
        g = win.current_page().grid
        g.table.selectRow(row)
        g.remove_selected()
        settle(app)
    assert q.factor_names == ["Tür", "Catalyst"] and q.response_names == ["Dahil"]
    assert not [m for m in win.messages if m[0] == "Ad kullanılamaz"]
    win.go_to(1)
    settle(app)
    win.current_page().grid.add_row("Yeni")          # insert
    apply_factor_items(q, list(reversed([dict(f) for f in q.factors])), {})    # reorder
    apply_response_items(q, [{"name": "Ek", "abbr": "Ek", "unit": ""}] + [dict(r) for r in q.responses], {})
    assert q.factor_names == ["Yeni", "Catalyst", "Tür"] and q.response_names == ["Ek", "Dahil"]
    assert column(q, "Tür") == tur and column(q, "Dahil") == dahil
    # still refused: a new reserved name, an emptied name, a duplicate
    assert "ayrılmış" in name_problem(q.factors, [{"name": "Dahil/Hariç"}] + q.factors[1:], [], "faktör")
    assert "boş" in name_problem(q.factors, [{"name": ""}] + q.factors[1:], [], "faktör")
    assert "kullanılıyor" in name_problem(q.factors, [{"name": "Tür"}] + q.factors[1:], [], "faktör")
    # deleting the row above an item that is empty already is no emptying
    assert name_problem([{"name": "A"}, {"name": ""}, {"name": "C"}], [{"name": ""}, {"name": "C"}], [], "faktör") is None
