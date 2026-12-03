"""QA cycle 3 regressions (synthetic projects only).

* D1/D2: a factor or response cannot be renamed to a name that is already taken (another
  factor, another response, a reserved column): the edit is refused with a Turkish reason and
  no data moves between worksheet columns; swapping names moves both columns.
* D3: a failed save/export gives a Turkish message per kind of OSError, leaves no .tmp and the
  previous file untouched; opening a folder is a Turkish message; a .doeproj with a UTF-8 BOM
  opens.
* D4/D5: switching a factor's kind converts its worksheet values (80.0 <-> '80'), reports the
  ones that fit no level and drops squares of a qualitative factor from the per-response models.
* D8-D10: default save names are valid Windows names in an absolute folder; '&' in a recent path
  is shown; long names in the Proje tree are elided in the middle with a plain tooltip.
"""

import json
import os
import stat

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QItemSelectionModel, QSettings, Qt  # noqa: E402
from PySide6.QtWidgets import QFileDialog  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui import engine, tabular  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.grids import apply_factor_items, apply_response_items, switch_levels  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402
from doe_gui.project import Project, ProjectError, file_error, safe_file_name  # noqa: E402
from doe_gui.texts import error_message  # noqa: E402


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


def columns(p, *names):
    return [tuple(r.get(n) for n in names) for r in p.worksheet]


# --- D1 / D2: renames ----------------------------------------------------------------------
def test_factor_rename_to_taken_name_is_refused_and_moves_nothing(win, app):
    win.go_to(1)
    g = win.page_by_name("FactorsPage").grid
    before = columns(win.project, "Temperature", "Time")
    g.table.item(0, 0).setText("Time")          # typo: the name of factor 2
    settle(app)
    assert win.project.factor_names == ["Temperature", "Time", "Catalyst"]
    assert win.messages[-1][0] == "Ad kullanılamaz" and "'Time'" in win.messages[-1][1]
    assert g.table.item(0, 0).text() == "Temperature"   # the cell shows the old name again
    g.table.item(0, 0).setText("Temperature")
    settle(app)
    assert columns(win.project, "Temperature", "Time") == before
    for taken in ("Yield", "run_order", "include"):     # a response, reserved columns
        g.table.item(1, 0).setText(taken)
        settle(app)
        assert win.project.factor_names[1] == "Time" and win.messages[-1][0] == "Ad kullanılamaz"
    assert columns(win.project, "Temperature", "Time") == before
    assert all("Yield" in r for r in win.project.worksheet)


def test_response_rename_to_taken_name_is_refused(win, app):
    win.go_to(2)
    g = win.page_by_name("ResponsesPage").grid
    before = columns(win.project, "Yield", "Impurity", "Temperature")
    for taken in ("Impurity", "Temperature", "std_order"):
        g.table.item(0, 0).setText(taken)
        settle(app)
        assert win.project.response_names == ["Yield", "Impurity"]
        assert win.messages[-1][0] == "Ad kullanılamaz"
    g.table.item(0, 0).setText("Yield")
    settle(app)
    assert columns(win.project, "Yield", "Impurity", "Temperature") == before


def test_add_row_with_taken_name_is_refused(win, app):
    win.go_to(1)
    g = win.page_by_name("FactorsPage").grid
    g.add_row("Yield")
    assert win.project.factor_names == ["Temperature", "Time", "Catalyst"]
    assert win.messages[-1][0] == "Ad kullanılamaz"


def test_apply_items_refuse_duplicates_and_swap_by_position():
    p = engine.example_project()
    engine.simulate_example_responses(p)
    temp, time = columns(p, "Temperature"), columns(p, "Time")
    items = [dict(f) for f in p.factors]
    items[0]["name"] = "Time"
    with pytest.raises(ValueError, match="başka bir faktör"):
        apply_factor_items(p, items, {"Temperature": "Time"})
    assert p.factor_names == ["Temperature", "Time", "Catalyst"]
    items = [dict(f) for f in p.factors]
    items[0]["name"], items[1]["name"] = "Time", "Temperature"        # swap in one edit
    p.optimizer["limits"] = {"Temperature": [40, 50]}
    apply_factor_items(p, items, {"Temperature": "Time", "Time": "Temperature"})
    assert columns(p, "Time") == temp and columns(p, "Temperature") == time
    assert p.optimizer["limits"] == {"Time": [40, 50]}
    items = [dict(r) for r in p.responses]
    items[0]["name"] = "Catalyst"
    with pytest.raises(ValueError, match="faktör için kullanılıyor"):
        apply_response_items(p, items, {"Yield": "Catalyst"})
    assert p.response_names == ["Yield", "Impurity"] and all("Catalyst" in r for r in p.worksheet)


# --- D3: file errors -----------------------------------------------------------------------
def readonly(path):
    path.write_bytes(b"old")
    os.chmod(path, stat.S_IREAD)


def test_failed_save_and_export_are_turkish_and_leave_no_tmp(win, app, tmp_path):
    for name in ("p.doeproj", "t.xlsx", "t.csv"):
        readonly(tmp_path / name)
    try:
        assert not win.save_to(tmp_path / "p.doeproj")
        win.go_to(3)
        ws = win.page(WorksheetPage)
        ws.export_file(str(tmp_path / "t.xlsx"))
        ws.export_file(str(tmp_path / "t.csv"))
        texts = [m[1] for m in win.messages[-3:]]
        for t in texts:
            assert "Dosya yazılamadı" in t and "salt okunur" in t
            assert "Errno" not in t and "Beklenmeyen" not in t and "Permission" not in t
        for name in ("p.doeproj", "t.xlsx", "t.csv"):
            assert (tmp_path / name).read_bytes() == b"old"            # untouched
            assert not (tmp_path / (name + ".tmp")).exists()
    finally:
        for f in tmp_path.iterdir():
            os.chmod(f, stat.S_IWRITE | stat.S_IREAD)


def test_missing_drive_and_folder_messages(win, tmp_path):
    p = engine.example_project()
    # an unknown drive: Windows has no drive letter "Ö:"
    with pytest.raises(ProjectError, match="Klasör veya sürücü bulunamadı|Dosya adı geçersiz|yazılamadı"):
        p.save("Ö:\\yok\\p.doeproj")
    with pytest.raises(ProjectError, match="klasör"):
        Project.load(tmp_path)
    assert not win.open_project(tmp_path, ask=False)                   # a folder as argument
    assert "klasör" in win.messages[-1][1] and "Errno" not in win.messages[-1][1]
    e = file_error(FileNotFoundError(2, "No such file"), tmp_path / "a" / "b.csv", writing=True)
    assert "sürücü bulunamadı" in str(e)
    e = file_error(OSError(28, "No space left"), tmp_path / "b.csv", writing=True)
    assert "boş yer yok" in str(e)
    assert "Errno" not in error_message(PermissionError(13, "Permission denied", str(tmp_path / "z.txt")))


def test_successful_save_replaces_and_bom_file_opens(win, tmp_path):
    path = tmp_path / "p.doeproj"
    win.project.save(path)
    assert not (tmp_path / "p.doeproj.tmp").exists()
    raw = path.read_bytes()
    path.write_bytes(b"\xef\xbb\xbf" + raw)
    assert Project.load(path).factor_names == ["Temperature", "Time", "Catalyst"]


# --- D4 / D5: kind switches --------------------------------------------------------------
def switch_kind(win, app, row, kind):
    g = win.page_by_name("FactorsPage").grid
    c = g.table.cellWidget(row, 3)
    c.setCurrentIndex(c.findData(kind))
    settle(app)
    return g


def test_kind_switch_converts_worksheet_values_in_one_undo_step(win, app):
    win.go_to(1)
    before = [r["Temperature"] for r in win.project.worksheet]
    assert set(before) == {40.0, 60.0, 80.0}
    n_undo = len(win.undo_stack)
    g = switch_kind(win, app, 0, "categorical")
    assert win.project.factors[0]["levels"] == ["40", "60", "80"]     # the column's own values
    assert [r["Temperature"] for r in win.project.worksheet] == [str(int(v)) for v in before]
    assert len(win.undo_stack) == n_undo + 1
    g.table.item(0, 4).setText("40, 80, 100")                           # 60 is no level now
    settle(app)
    assert "60" in win.messages[-1][1] and "hiçbir seviyeye uymuyor" in win.messages[-1][1]
    switch_kind(win, app, 0, "continuous")
    f = win.project.factors[0]
    assert (f["low"], f["high"]) == (40.0, 100.0)
    assert [r["Temperature"] for r in win.project.worksheet] == before   # numbers again
    win.undo()
    win.undo()
    win.undo()
    assert [r["Temperature"] for r in win.project.worksheet] == before
    assert win.project.factors[0].get("kind", "continuous") == "continuous"


def test_switch_levels_fallback():
    p = Project()
    p.worksheet = [{"X": 1.0}, {"X": 1.0}]
    assert switch_levels(p, "X") == ["A", "B"]                            # one distinct value
    p.worksheet = [{"X": 0.5}, {"X": 2.0}, {"X": None}]
    assert switch_levels(p, "X") == ["0.5", "2"]


def test_qualitative_switch_drops_square_terms(win, app):
    win.project.fit["models"] = {"Yield": ["1", "Temperature", "Time", "Temperature^2", "Time^2",
                                           "Temperature*Time"]}
    win.go_to(1)
    switch_kind(win, app, 0, "categorical")
    assert win.project.fit["models"]["Yield"] == ["1", "Temperature", "Time", "Time^2", "Temperature*Time"]
    assert "Temperature^2" in win.messages[-1][1] and "çıkarıldı" in win.messages[-1][1]


# --- D8 / D9 / D10 -------------------------------------------------------------------------
def test_safe_file_name():
    assert safe_file_name("Örnek: Kimyasal reaksiyon (3 faktör)") == "Örnek - Kimyasal reaksiyon (3 faktör)"
    assert safe_file_name('a/b\\c?d*e"f<g>h|i') == "a-b-c-d-e-f-g-h-i"
    assert safe_file_name("CON") == "_CON" and safe_file_name("nul.txt") == "_nul.txt"
    assert safe_file_name("  ...  ", "proje") == "proje" and safe_file_name("x. ") == "x"
    assert len(safe_file_name("x" * 500)) == 120


def test_default_save_names_are_valid_and_absolute(win, monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (seen.append(a[2]), ("", ""))[1]))
    win.project.name = "Deney: A/B?"
    win.save_project_as()
    win.export_report_dialog()
    win.go_to(3)
    win.page(WorksheetPage).export_dialog()
    assert len(seen) == 3
    for s in seen:
        assert os.path.isabs(s) and not any(ch in os.path.basename(s) for ch in ':*?"<>|')
    win.save_to(tmp_path / "saved.doeproj")
    seen.clear()
    win.save_project_as()
    assert os.path.dirname(seen[0]) == str(tmp_path)                     # the project's folder


def test_recent_path_with_ampersand(win, tmp_path):
    p = tmp_path / "A&B proje.doeproj"
    win.save_to(p)
    a = win.recent_menu.actions()[0]
    assert a.text().replace("&&", "&") == str(p.resolve()) and "A&&B" in a.text()


def test_tree_long_names_elided_in_middle_with_tooltip(win, app):
    t = json.dumps(win.project.to_dict(), ensure_ascii=False)
    long1, long2 = "Reaktör iç sıcaklığı ölçüm noktası bölge 1", "Reaktör iç sıcaklığı ölçüm noktası bölge 2"
    t = t.replace('"Temperature"', json.dumps(long1)).replace('"Time"', json.dumps(long2 + " <b>x</b>"))
    win.set_project(Project.from_dict(json.loads(t)), None)
    assert win.tree.textElideMode() == Qt.ElideMiddle
    root = win.tree.topLevelItem(0)
    leaves = [root.child(k).child(j) for k in range(root.childCount()) for j in range(root.child(k).childCount())]
    tips = {lf.text(0): lf.toolTip(0) for lf in leaves}
    assert tips[f"{long1} (°C)"] == f"<p>{long1} (°C)</p>"
    assert "&lt;b&gt;x&lt;/b&gt;" in tips[f"{long2} <b>x</b> (dk)"]      # escaped, never rich text
    assert tips["Yield (%)"] == ""                                           # short: no tooltip


# --- extras ---------------------------------------------------------------------------------
def test_parse_number_thousands_separators():
    from doe_gui.project import AmbiguousNumber, parse_number

    assert parse_number("1.234,5") == 1234.5 and parse_number("1,234.5") == 1234.5
    assert parse_number("-1.234.567") == -1234567.0 and parse_number("1,234,567") == 1234567.0
    assert parse_number("1,5") == 1.5 and parse_number("1,234") == 1.234       # one separator: decimal
    for bad in ("12.34,5", "1,2,3", "1.2.3", "1.234,5.6"):
        with pytest.raises(AmbiguousNumber, match="belirsiz"):
            parse_number(bad)
    assert tabular._cell("1.234,5") == 1234.5                                    # import uses it too


def test_paste_turkish_formatted_numbers(win, app):
    from PySide6.QtGui import QGuiApplication

    win.go_to(3)
    ws = win.page(WorksheetPage)
    col = ws.columns.index("Yield")
    QGuiApplication.clipboard().setText("1.234,5\n1,234.5\n12.34,5")
    ws.table.setCurrentCell(0, col)
    ws.paste()
    assert ws.rows[0]["Yield"] == 1234.5 and ws.rows[1]["Yield"] == 1234.5
    assert "Satır 3" in win.messages[-1][1] and "belirsiz" in win.messages[-1][1]


# --- D6: chart plot areas ------------------------------------------------------------------
def test_term_tick_keeps_interaction_star():
    from doe_gui.charts import term_tick

    long_a, long_b = "Reaktör iç sıcaklığı ölçüm noktası", "Bekleme süresi karıştırma sonrası"
    assert term_tick(f"{long_a}*{long_b}", {long_a: "Sıc", long_b: "Bek"}, 22) == "Sıc*Bek"
    t = term_tick(f"{long_a}*{long_b}", {}, 16)
    assert t.count("*") == 1 and len(t) <= 16 and t.startswith("Re")
    assert term_tick(f"{long_a}^2", {}, 16).endswith("^2")
    assert term_tick("Time*Catalyst", None, 22) == "Time*Catalyst"


def _fitted(win, size, long=False):
    from doe_gui.pages.analysis_page import AnalysisPage
    from doe_gui.pages.optimize_page import OptimizePage

    if long:
        t = json.dumps(win.project.to_dict(), ensure_ascii=False)
        for a, b in {"Temperature": "Reaktör İç Sıcaklığı Ölçüm Noktası Üst Bölge",
                     "Time": "Bekleme Süresi Karıştırma Sonrası Dinlenme",
                     "Yield": "Toplam Ürün Verimi Kurutma Sonrası Ağırlıkça Yüzde"}.items():
            t = t.replace(f'"{a}"', json.dumps(b))
        win.set_project(Project.from_dict(json.loads(t)), None)
    win.resize(*size)
    win.show()
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    win.tasks.wait(120)
    win.go_to(5)
    op = win.page(OptimizePage)
    op.run_optimize()
    win.tasks.wait(120)
    return win.page(AnalysisPage), op


def _boxes(canvas):
    canvas.draw()
    r = canvas.figure.canvas.get_renderer()
    ax = canvas.figure.axes[0]
    scale = 100 / canvas.figure.dpi   # device pixels -> logical px
    return ax, r, ax.get_window_extent().height * scale


def _not_clipped(canvas):
    """The canvas lies inside its parent: no layout squeezes a parent below the chart's minimum."""
    parent = canvas.parentWidget()
    return parent.rect().contains(canvas.geometry()) and canvas.height() >= canvas.minimumHeight()


def test_sweet_spot_plot_area_at_default_size(win, app):
    _, op = _fitted(win, (1400, 900))
    op.plot_tabs.setCurrentIndex(1)
    settle(app, 8)
    c = op.sweet_canvas
    ax, r, h = _boxes(c)
    assert h >= 250, h
    assert _not_clipped(c) and _not_clipped(op.contour_canvas)
    axes_box = ax.get_window_extent(r)
    assert not ax.title.get_window_extent(r).overlaps(axes_box)
    legend = c.figure.legends[0].get_window_extent(r)
    assert legend.y1 <= axes_box.y0 and legend.y0 >= 0                     # below the axes, inside


def test_analysis_charts_readable_at_1024_with_long_names(win, app):
    from doe_gui import charts

    ap, _ = _fitted(win, (1024, 700), long=True)
    win.go_to(4)
    settle(app, 8)
    for c in (ap.sof_canvas, ap.coef_canvas, ap.obs_canvas, ap.npp_canvas):
        ax, r, h = _boxes(c)
        assert h >= 120, (ax.get_title(), h)
        assert _not_clipped(c), ax.get_title()
        fig_w = c.figure.get_figwidth() * c.figure.dpi
        title = ax.title.get_window_extent(r)
        assert title.x0 >= 0 and title.x1 <= fig_w + 1, ax.get_title()      # not cut ...
        assert title.height < 24 * c.figure.dpi / 100, ax.get_title()       # ... and one line
        assert c.minimumHeight() >= charts.CHART_MIN_PX
    ticks = [t.get_text() for t in ap.coef_canvas.figure.axes[0].get_xticklabels()]
    assert any("*" in t for t in ticks), ticks                               # interaction keeps '*'
    assert all(len(t) <= charts.ROTATED_TICK_CHARS for t in ticks), ticks    # rotated: shorter labels
    ax, r, h = _boxes(ap.npp_canvas)
    ylab = ax.yaxis.label.get_window_extent(r)
    assert ylab.y0 >= 0 and ylab.y1 <= c.figure.get_figheight() * c.figure.dpi   # y label not clipped


# --- D7: big worksheets ----------------------------------------------------------------------
def big_project(n):
    p = engine.example_project()
    p.responses = [{"name": f"Y{k}", "unit": ""} for k in range(30)]
    p.goals = {}
    p.worksheet = [{"run_order": i + 1, "std_order": i + 1, "run_type": "imported", "exp_name": f"N{i + 1}",
                    "include": True, "Temperature": 60.0, "Time": 30.0, "Catalyst": 2.0,
                    **{f"Y{k}": float((i * 31 + k * 7) % 97) / 7 for k in range(30)}} for i in range(n)]
    return p


def test_worksheet_is_a_model_view_without_row_widgets(win, app):
    from PySide6.QtWidgets import QComboBox, QTableView, QTableWidget

    win.go_to(3)
    ws = win.page(WorksheetPage)
    assert isinstance(ws.table, QTableView) and not isinstance(ws.table, QTableWidget)
    assert not [c for c in ws.table.viewport().findChildren(QComboBox) if c.isVisible()]   # painted, not widgets
    resets = []
    ws.model.modelReset.connect(lambda: resets.append(1))
    yield_col = ws.columns.index("Yield")
    ws.table.item(0, yield_col).setText("12,5")
    ws.set_included(2, False)
    ws.table.setCurrentCell(3, yield_col)
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.clipboard().setText("1\n2")
    ws.paste()
    ws.table.selectionModel().select(ws.model.index(5, yield_col), QItemSelectionModel.ClearAndSelect)
    ws.clear_selected()
    settle(app)
    assert not resets                                           # edits repaint rows, never rebuild
    assert ws.rows[0]["Yield"] == 12.5 and ws.rows[3]["Yield"] == 1.0 and ws.rows[5]["Yield"] is None
    assert ws.table.item(2, yield_col).background().color().name() == theme_color("excluded")
    assert ws.table.item(2, yield_col).foreground().color().name() == theme_color("excluded_fg")
    assert ws.table.item(2, ws.columns.index("include")).text() == "Hariç"
    assert ws.model.headerData(16, Qt.Vertical) == "17"
    ws.table.selectionModel().select(ws.model.index(2, ws.columns.index("include")),
                                     QItemSelectionModel.ClearAndSelect)
    ws.copy()
    assert QGuiApplication.clipboard().text() == "Hariç"
    combo = ws.table.include_editor(2)                         # one click: a real combo box to choose with
    assert combo.currentText() == "Hariç"
    combo.setCurrentIndex(combo.findData(True))
    settle(app)
    assert ws.rows[2]["include"] is True and win.undo_stack[-1][0] == "Dahil/Hariç"
    assert win.undo() and ws.rows[2]["include"] is False


def theme_color(token):
    from doe_gui import theme

    return theme.color(token)


def test_copy_state_shares_nothing_mutable():
    from doe_gui.mainwindow import copy_state

    state = {"worksheet": [{"a": 1.0, "b": "x"}, {"a": [1, 2]}], "fit": {"models": {"Y": ["1"]}}}
    c = copy_state(state)
    assert c == state
    assert c["worksheet"][0] is not state["worksheet"][0] and c["worksheet"][1]["a"] is not state["worksheet"][1]["a"]
    assert c["fit"]["models"]["Y"] is not state["fit"]["models"]["Y"]


BIG_OPEN_REPS = 3    # fresh windows timed for "open"
BIG_STEP_REPS = 5    # edit / undo / redo / include cycles
# CPU seconds of ``_reference_work`` on the idle dev machine: the top of its range (min of 8:
# 0.23-0.27 s), so an idle run keeps the limits exactly. The load factor max(1, measured /
# REF_IDLE) scales the limits: under load the reference and the steps inflate alike (8 busy
# processes on 8 cores: reference 0.36-0.41 s, undo 0.30-0.33 s; undo per reference 0.73-0.91
# loaded vs 0.73-0.80 idle; open 5.1 vs 5.1-5.4).
REF_IDLE = 0.27


def _reference_work(rows: list[dict]) -> float:
    """CPU seconds of a fixed piece of pure-Python work like the worksheet's (copying and sorting
    5000 row dicts, integer arithmetic). It calls no application code, so a slower copy_state or
    _fit_columns does not slow it down too."""
    import time

    t = time.process_time()
    for _ in range(30):
        c = [dict(r) for r in rows]
        c.sort(key=lambda r: r["run_order"])
    sum(i * i for i in range(1_000_000))
    return time.process_time() - t


def test_big_worksheet_is_fast(win, app, tmp_path):
    """Timed in CPU seconds of this process (``process_time``), not wall time, as the minimum of
    several repetitions per step (the standard estimator of a cost without noise: other programs
    only ever add time), against limits that catch a 2x slowdown on an idle machine (idle: open
    1.1-1.4 s, undo/redo 0.16-0.20 s, edit/include ~0.05 s CPU; Windows ticks 15.6 ms).

    Sustained load (DaVinci Resolve, ffmpeg) inflates even the minimum: undo 0.31-0.39 s on main
    and branches alike. So the limits are scaled by a load factor measured in the same run,
    between the repetitions: ``_reference_work`` against its idle cost ``REF_IDLE`` (1 when
    idle or faster). A 2x slowdown doubles the step but not the reference, so it stays red
    loaded or idle; the failure message shows every repetition and the factor."""
    import time

    proto = big_project(5000).worksheet
    refs, opens = [], []
    for k in range(BIG_OPEN_REPS):
        w = win if k == BIG_OPEN_REPS - 1 else MainWindow(
            settings=QSettings(str(tmp_path / f"open{k}.ini"), QSettings.IniFormat), interactive=False)
        try:
            w.set_project(big_project(5000), None)
            w.resize(1400, 900)
            w.show()
            settle(app)
            refs.append(_reference_work(proto))
            t0 = time.process_time()
            w.go_to(3)
            settle(app)
            opens.append(time.process_time() - t0)
        finally:
            if w is not win:
                dispose(w)
    ws = win.page(WorksheetPage)
    col = ws.columns.index("Y0")
    steps: dict[str, list] = {}

    def timed(name, fn):
        t = time.process_time()
        fn()
        settle(app)
        steps.setdefault(name, []).append(time.process_time() - t)

    for k in range(BIG_STEP_REPS):
        refs.append(_reference_work(proto))
        timed("edit", lambda: ws.table.item(1, col).setText(str(5 + k)))
        timed("undo", win.undo)
        timed("redo", win.redo)
        timed("include", lambda: ws.set_included(3, k % 2 == 1))
        assert ws.rows[1]["Y0"] == 5.0 + k and ws.rows[3]["include"] is (k % 2 == 1)
    load = max(1.0, min(refs) / REF_IDLE)
    times = {"open": min(opens), **{k: min(v) for k, v in steps.items()}}
    # QA3 D7; the old table took 120 s / 69 s (edit), 30 s (undo). 2x idle (>= 2.2 s / >= 0.31 s) is red.
    assert times["open"] < 2.0 * load and max(v for k, v in times.items() if k != "open") < 0.30 * load,         (times, load, refs, opens, steps)


def test_unchanged_editor_commit_changes_nothing(win, app):
    """Review C1: opening a cell editor and committing without a change must not write the shown
    (rounded) text back: no precision loss, fits kept, not dirty, no undo step. Every column kind."""
    from doe_gui.pages.worksheet_page import WorksheetModel  # noqa: F401

    p = win.project
    p.responses.append({"name": "Oran", "abbr": "Oran", "unit": "", "derived": True})
    p.factors[2] = {"name": "Catalyst", "abbr": "Cat", "unit": "g", "kind": "categorical", "levels": ["1", "2", "3"]}
    for i, row in enumerate(p.worksheet):
        row["Oran"] = 1.23456789012345 + i
        row["Yield"] = 61.123456789012345
        row["Catalyst"] = str(int(row["Catalyst"]))
    win.set_project(p, None)
    win.go_to(3)
    ws = win.page(WorksheetPage)
    sentinel = object()
    win.fits = sentinel
    before = [dict(r) for r in ws.rows]
    n_undo = len(win.undo_stack)
    for col in ("Oran", "Yield", "Temperature", "Catalyst", "exp_name", "include"):
        index = ws.model.index(0, ws.columns.index(col))
        ws.table.setCurrentIndex(index)
        ws.table.edit(index)
        editor = ws.table.indexWidget(index)
        assert editor is not None, col
        ws.table.itemDelegateForIndex(index).setModelData(editor, ws.model, index)   # commit unchanged
        ws.table.closePersistentEditor(index)
        settle(app)
    assert [dict(r) for r in ws.rows] == before                     # bit for bit (== on floats)
    assert ws.rows[0]["Oran"] == before[0]["Oran"] and repr(ws.rows[0]["Oran"]).count("4567890123") == 1
    assert win.fits is sentinel and not win.dirty and len(win.undo_stack) == n_undo
    ws.table.item(0, ws.columns.index("Oran")).setText("2,5")       # a real edit still works
    assert ws.rows[0]["Oran"] == 2.5 and win.fits is None and len(win.undo_stack) == n_undo + 1
