"""Design wizard, headless: the 5 steps driven through the widgets, the result compared with the
CLI; pre-filling on re-open, the warning before measured data is discarded, Kapat changes
nothing, validation messages, constraints, one undo step."""

import csv
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402

from doe.cli import main as cli_main  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import WORKSHEET, MainWindow  # noqa: E402
from doe_gui.project import Project  # noqa: E402
from doe_gui.texts import candidate_reason  # noqa: E402

EXAMPLE_FACTORS = (("Temperature", "°C", "40 – 80"), ("Time", "dk", "10 - 50"), ("Catalyst", "g", "1 .. 3"))


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.resize(1400, 900)
    yield w
    dispose(w)


def _type(app, grid, row, col, text):
    grid.table.item(row, col).setText(text)
    app.processEvents()
    app.processEvents()


def _add(app, grid, name):
    """Type a name into the grid's 'Ekle...' row (the spreadsheet way to add an item)."""
    n = grid.table.rowCount() - 1
    assert grid.table.item(n, 0).text() == "Ekle..."
    _type(app, grid, n, 0, name)
    return n


def _drive_to_select(app, win, objective="rsm", wait=True):
    wiz = win.new_design()
    assert wiz is not None and wiz.isVisible()
    assert [wiz.bar.state_of(i) for i in range(5)] == ["current", "todo", "todo", "todo", "todo"]
    assert not wiz.back_btn.isEnabled() and not wiz.finish_btn.isEnabled()
    wiz.tiles[objective].click()
    assert "RSM" in wiz.objective_info.text() or objective != "rsm"
    assert wiz.next(), win.messages
    for name, unit in (("Yield", "%"), ("Impurity", "%")):
        n = _add(app, wiz.responses, name)
        _type(app, wiz.responses, n, 2, unit)
    assert wiz.project.response_names == ["Yield", "Impurity"]
    assert wiz.responses.count.text() == "Yanıtlar: 2"
    assert [wiz.bar.state_of(i) for i in range(5)] == ["done", "current", "todo", "todo", "todo"]
    assert wiz.next(), win.messages
    for name, unit, settings in EXAMPLE_FACTORS:
        n = _add(app, wiz.factors, name)
        _type(app, wiz.factors, n, 2, unit)
        _type(app, wiz.factors, n, 4, settings)
    assert [(f["name"], f["low"], f["high"]) for f in wiz.project.factors] == [
        ("Temperature", 40, 80), ("Time", 10, 50), ("Catalyst", 1, 3)]
    assert not win.messages, win.messages
    assert wiz.next(), win.messages
    if not wait:
        return wiz
    assert win.tasks.wait(60)
    return wiz


def test_wizard_rsm_ccf_worksheet_equals_cli_design(app, win, tmp_path):
    before = win.project.to_dict()
    wiz = _drive_to_select(app, win)
    assert win.project.to_dict() == before  # the wizard works on a copy
    assert [wiz.bar.state_of(i) for i in range(5)][3] == "current"
    groups = {c["key"]: c["group"] for c in wiz.candidates["candidates"]}
    assert groups == {"ccf": "recommended", "ccc": "alternative", "bbd": "alternative", "d_optimal": "alternative"}
    assert wiz.selected_key == "ccf"  # the recommended design comes pre-selected
    tops = [wiz.table.topLevelItem(i).text(0) for i in range(wiz.table.topLevelItemCount())]
    assert tops == ["Önerilen", "Alternatif", "Kriter karşılanmadı"]
    assert wiz.table.topLevelItem(0).child(0).text(0) == "CCF"
    assert [wiz.summary_labels[k].text() for k in ("total", "residual", "lack_of_fit", "pure_error")] == \
        ["17", "7", "5", "2"]
    wiz.select_candidate("ccf")
    assert wiz.finish_btn.isEnabled()
    assert wiz.next()
    summary = {wiz.summary.item(i, 0).text(): wiz.summary.item(i, 1).text() for i in range(wiz.summary.rowCount())}
    assert summary["Amaç"] == "Optimizasyon (RSM)" and summary["Tasarım"] == "CCF"
    assert summary["N = toplam deney"] == "17" and summary["Merkez noktası"] == "3"
    request = wiz.candidate()["request"]
    assert wiz.finish()
    assert win.tasks.wait(60)
    assert not wiz.isVisible() and not win.messages, win.messages

    p = win.project
    assert p.factor_names == ["Temperature", "Time", "Catalyst"] and p.response_names == ["Yield", "Impurity"]
    assert p.design["objective"] == "rsm" and p.fit["model"] == "quadratic"
    assert win.current_index == WORKSHEET and win.undo_stack[-1][0] == "Tasarım sihirbazı"
    # the worksheet is the CLI's design for the same factors and request
    cfg = {"factors": p.engine_factors(), "design": request}
    (tmp_path / "d.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli_main(["design", "--config", str(tmp_path / "d.json"), "--out", str(tmp_path / "d.csv")]) == 0
    with open(tmp_path / "d.csv", newline="", encoding="utf-8") as fh:
        cli = list(csv.DictReader(fh))
    assert len(p.worksheet) == len(cli) == 17
    for g, c in zip(p.worksheet, cli):
        assert g["run_order"] == int(c["run_order"]) and g["std_order"] == int(c["std_order"])
        assert g["run_type"] == c["run_type"] and g["exp_name"] == f"N{g['std_order']}" and g["include"] is True
        for name in p.factor_names:
            assert g[name] == float(c[name])
        assert g["Yield"] is None and g["Impurity"] is None
    ws = win.pages[WORKSHEET]
    assert ws.table.rowCount() == 17 and ws.columns[:4] == ["std_order", "exp_name", "run_order", "include"]
    # one undo step takes the whole wizard back, redo brings it again
    assert win.undo() and win.project.factors == [] and win.project.worksheet == []
    assert win.redo() and len(win.project.worksheet) == 17


def test_reopened_wizard_is_prefilled_and_warns_before_discarding_data(app, win):
    assert win.open_example()
    measured = [r["Yield"] for r in win.project.worksheet]
    wiz = win.open_wizard()
    assert wiz.tiles["rsm"].isChecked()  # 1.2 project: objective implied by its quadratic model
    assert wiz.project.response_names == win.project.response_names
    wiz.next()
    assert wiz.responses.table.item(0, 0).text() == "Yield"
    wiz.next()
    assert wiz.factors.table.item(0, 4).text() == "40 – 80"
    assert wiz.data_warning.isVisibleTo(wiz)
    wiz.next()
    assert win.tasks.wait(60)
    assert wiz.selected_key == "ccf"  # the design the project was built from
    wiz.center_spin.setValue(4)
    wiz.compute_candidates()
    assert win.tasks.wait(60)
    assert wiz.candidate()["total_runs"] == 18
    assert win.project.worksheet[0]["Yield"] == measured[0]  # nothing applied yet
    assert wiz.finish() and win.tasks.wait(60)
    title, text = next(m for m in win.messages if m[0] == "Onay")
    assert "ölçümler silinecek" in text
    assert len(win.project.worksheet) == 18 and all(r["Yield"] is None for r in win.project.worksheet)
    assert win.undo() and [r["Yield"] for r in win.project.worksheet] == measured


def test_close_changes_nothing(app, win):
    assert win.open_example()
    before, steps = win.project.to_dict(), len(win.undo_stack)
    wiz = win.open_wizard()
    wiz.next()
    wiz.next()
    _type(app, wiz.factors, 0, 0, "Sıcaklık")
    assert wiz.project.factor_names[0] == "Sıcaklık"
    wiz.close_btn.click()
    assert not wiz.isVisible()
    assert win.project.to_dict() == before and len(win.undo_stack) == steps and not win.dirty


def test_validation_messages_and_settings_parsing(app, win):
    wiz = win.new_design()
    wiz.next()  # objective: screening is pre-selected
    assert not wiz.next()
    assert "En az bir yanıt" in win.messages[-1][1]
    _add(app, wiz.responses, "Y")
    assert wiz.next()
    n = _add(app, wiz.factors, "A")
    _type(app, wiz.factors, n, 4, "40 60")
    assert win.messages[-1][0] == "Geçersiz değer" and "40 – 60" in win.messages[-1][1]
    assert (wiz.project.factors[0]["low"], wiz.project.factors[0]["high"]) == (-1, 1)  # unchanged
    _type(app, wiz.factors, n, 4, "2,5 - 4")
    assert (wiz.project.factors[0]["low"], wiz.project.factors[0]["high"]) == (2.5, 4.0)
    n = _add(app, wiz.factors, "B")
    _type(app, wiz.factors, n, 4, "5 – 1")
    assert not wiz.next() and "üst değer alt değerden büyük" in win.messages[-1][1]
    kind = wiz.factors.table.cellWidget(n, 3)
    kind.setCurrentIndex(kind.findData("categorical"))
    app.processEvents()
    app.processEvents()
    assert wiz.project.factors[1]["kind"] == "categorical" and wiz.factors.table.item(n, 4).text() == "A, B"
    assert wiz.next()
    assert win.tasks.wait(60)
    assert {s["key"] for s in wiz.candidates["skipped"]} == set()  # screening: no CCD/BBD to skip
    labels = [wiz.table.topLevelItem(0).child(k).text(0) for k in range(wiz.table.topLevelItem(0).childCount())]
    assert labels


def test_constraints_allow_only_d_optimal_and_hold_in_the_design(app, win):
    wiz = win.new_design()
    wiz.tiles["rsm"].click()
    wiz.next()
    _add(app, wiz.responses, "Y")
    wiz.next()
    for name in ("A", "B"):
        n = _add(app, wiz.factors, name)
        _type(app, wiz.factors, n, 4, "0 – 10")
    wiz.constraint_check.setChecked(True)
    app.processEvents()
    t = wiz.constraint_table
    assert t.rowCount() == 1 and t.columnCount() == 5   # A, B, İşaret, Sınır, Kısıt
    for col, text in ((0, "1"), (1, "1"), (3, "15")):
        t.item(0, col).setText(text)
        app.processEvents()
    assert wiz.project.constraints == [{"coefficients": {"A": 1.0, "B": 1.0}, "type": "<=", "rhs": 15.0}]
    assert t.item(0, 4).text() == "A + B ≤ 15"
    assert not t.item(0, 4).flags() & Qt.ItemIsEditable
    assert wiz.next()
    assert win.tasks.wait(60)
    assert [c["key"] for c in wiz.candidates["candidates"]] == ["d_optimal"]
    reasons = {s["key"]: s["reason"] for s in wiz.candidates["skipped"]}
    assert set(reasons) == {"ccf", "ccc", "bbd"}
    for key in ("ccf", "ccc"):   # Box-Behnken is skipped for 2 factors anyway
        assert candidate_reason(reasons[key]).startswith("bazı deneyleri kısıtların dışında")
    assert "constraints" not in win.project.to_dict()["design"]
    assert win.project.constraints == []       # the wizard works on a copy until Bitir
    wiz.next()
    assert wiz.finish() and win.tasks.wait(60)
    assert all(r["A"] + r["B"] <= 15 + 1e-9 for r in win.project.worksheet)
    assert win.project.constraints[0]["rhs"] == 15.0
    win.undo()
    assert win.project.constraints == []       # one undo step takes the constraints back too


def test_design_errors_become_turkish_messages(app, win):
    p = Project()
    p.factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 1},
                 {"name": "B", "kind": "continuous", "low": 0, "high": 1}]
    p.design.update(type="box_behnken")
    win.set_project(p, None)
    assert win.generate_design()
    assert win.tasks.wait(60)
    title, text = win.messages[-1]
    assert title == "Tasarım oluşturulamadı" and "en az 3 faktör" in text and "Traceback" not in text
    assert win.project.worksheet == []


def _live_wizards(win):
    from PySide6.QtWidgets import QApplication

    from doe_gui.wizard import DesignWizard

    return [w for w in QApplication.allWidgets() if isinstance(w, DesignWizard) and w.parent() is win]


def test_reopening_the_wizard_leaves_at_most_one_dialog_alive(app, win):
    """[C1] Every open used to leave the previous dialog alive as a child of the window; ten of
    them made one theme switch take 12 s instead of 0.8 s."""
    assert win.open_example()
    for _ in range(5):
        wiz = win.open_wizard()
        wiz.close_btn.click()
        del wiz
    assert len(_live_wizards(win)) <= 1
    win.close()  # closing the window removes the last one too
    assert _live_wizards(win) == []


def test_typed_names_leave_no_highlighted_row(app, win):
    """[N1] After typing names into the 'Ekle...' row every name cell looks the same."""
    wiz = win.new_design()
    assert wiz.next()
    _add(app, wiz.responses, "Y")
    assert wiz.next()
    for name in ("A", "B", "C"):
        _add(app, wiz.factors, name)
    t = wiz.factors.table
    assert t.selectedIndexes() == []
    colours = {t.item(i, 0).background().color().name() for i in range(3)}
    assert len(colours) == 1
    assert t.currentRow() == 3  # ready for the next name in the 'Ekle...' row


# --- 1.3 increment B: power column, closing while a job runs ------------------------------
def test_power_column_and_min_power_filter(app, win):
    from doe_gui.texts import TIPS
    from doe_gui.wizard import COLUMNS

    wiz = _drive_to_select(app, win)
    col = COLUMNS.index("Güç (%)")
    assert wiz.table.headerItem().text(col) == "Güç (%)" and wiz.table.headerItem().toolTip(col) == TIPS["power"]
    assert "bizim tanımımız" in TIPS["power"]
    cands = {c["key"]: c for c in wiz.candidates["candidates"]}
    rows = {}
    for i in range(wiz.table.topLevelItemCount()):
        top = wiz.table.topLevelItem(i)
        for k in range(top.childCount()):
            key = top.child(k).data(0, Qt.UserRole)
            if key:
                rows[key] = top.child(k).text(col)
    assert rows == {k: f"{c['power']:.0f}" for k, c in cands.items()}
    # the column is wide enough for its header (no clipping)
    fm = wiz.table.header().fontMetrics()
    assert wiz.table.columnWidth(col) >= fm.horizontalAdvance("Güç (%)") + 8
    # the filter moves low-power designs to 'Kriter karşılanmadı'
    powers = sorted(c["power"] for c in cands.values())
    limit = int(powers[-1])
    assert powers[0] < limit
    wiz.min_power.setValue(limit)
    wiz.compute_candidates()
    assert win.tasks.wait(60)
    assert wiz.candidates["options"]["min_power"] == limit
    low = [c for c in wiz.candidates["candidates"] if c["power"] < limit]
    assert low and all(c["group"] == "not_met" and any(x.startswith("power") for x in c["not_met"]) for c in low)
    wiz.select_candidate(low[0]["key"])
    assert "güç" in wiz.design_info.text()


def test_closing_the_window_while_candidates_are_computed(app, tmp_path, monkeypatch):
    """Closing the main window deletes the wizard while its candidate job still runs; the late
    result must be dropped quietly (no RuntimeError 'already deleted', no traceback)."""
    import sys

    import shiboken6

    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *a: errors.append(a))
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    try:
        wiz = _drive_to_select(app, w, wait=False)
        assert w.tasks.busy
        w.dirty = False
        w.close()
        assert w.wizard is None and not shiboken6.isValid(wiz)
        assert w.tasks.wait(60)
        app.processEvents()
        assert errors == [] and w.tasks.last_traceback == ""
    finally:
        dispose(w)
