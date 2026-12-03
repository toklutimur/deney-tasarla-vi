"""Headless GUI tests (QT_QPA_PLATFORM=offscreen): drive the real main window.

Workflow: load example -> generate design -> fill responses -> fit -> optimise
-> save/reload project; results must equal the engine/CLI path.
"""

import os
import warnings

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from doe_gui import engine, theme  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.analysis_page import AnalysisPage  # noqa: E402
from doe_gui.pages.factors_page import FactorsPage, ResponsesPage  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage  # noqa: E402
from doe_gui.pages.notes_page import NotesPage  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402
from doe_gui.project import Project  # noqa: E402
from doe_gui.texts import SECTIONS  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.resize(1400, 900)
    yield w
    dispose(w)


def test_workbench_tree_toolbar_and_document_windows(win):
    """Workbench shell: project tree, labelled toolbar, tabbed document windows."""
    assert SECTIONS == ["Başlangıç", "Faktörler", "Yanıtlar", "Çalışma Tablosu", "Analiz", "Optimizasyon", "Notlar"]
    root = win.tree.topLevelItem(0)
    assert [root.child(k).text(0) for k in range(root.childCount())] == [
        "Faktörler (0)", "Yanıtlar (0)", "Çalışma Tablosu", "Analiz", "Optimizasyon", "Notlar"]
    labels = [a.text() for a in win.toolbar.actions() if not a.isSeparator()]
    assert labels == ["Yeni tasarım", "Aç", "Kaydet", "Çalışma tablosu", "Analiz", "Optimizasyon", "Rapor"]
    assert all("Yakında" not in a.toolTip() for a in win.toolbar.actions())
    assert win.mdi.viewMode() == win.mdi.ViewMode.TabbedView
    for i in range(len(SECTIONS)):
        win.go_to(i)
        assert win.mdi.currentSubWindow().widget() is win.pages[i] and win.current_index == i
        assert win.status_step.text() == f"Pencere: {SECTIONS[i]}"
    # the tree opens windows too
    win._tree_clicked(root.child(2))
    assert win.current_index == 3 and win.mdi.currentSubWindow().widget() is win.pages[3]
    # closing a tab hides it; opening it again brings the same page back
    win.mdi.currentSubWindow().close()
    win.go_to(3)
    assert win.mdi.currentSubWindow().widget() is win.pages[3]
    assert win.open_example()
    assert root is not win.tree.topLevelItem(0)
    root = win.tree.topLevelItem(0)
    assert root.text(0) == win.project.name and root.child(0).text(0) == "Faktörler (3)"
    assert [root.child(0).child(k).text(0) for k in range(3)] == ["Temperature (°C)", "Time (dk)", "Catalyst (g)"]


def test_start_screen_tiles_and_recent_projects(win, tmp_path):
    from doe_gui.start_page import StartPage

    sp = win.page(StartPage)
    assert win.current_index == 0 and win.mdi.currentSubWindow().widget() is sp
    assert [b.text().replace("\n", " ") for b in sp.tiles.values()] == [
        "Yeni tasarım (sihirbaz)", "Proje aç...", "Örnek proje"]
    assert all(b.isEnabled() and "Yakında" not in b.toolTip() for b in sp.tiles.values())
    assert sp.recent_empty.isVisibleTo(win) and not sp.recent.isVisibleTo(win)
    sp.tiles["example"].click()
    assert win.project.example and win.current_index == 3  # the worksheet opens
    path = tmp_path / "a.doeproj"
    assert win.save_to(path)
    win.go_to(0)
    assert sp.recent.count() == 1 and str(path.resolve()) in sp.recent.item(0).text()
    assert not sp.recent_empty.isVisibleTo(win)
    win.new_project()
    sp.recent.itemActivated.emit(sp.recent.item(0))
    assert win.path == path and win.project.example
    wiz = None
    try:
        sp.tiles["wizard"].click()  # a project with content: a new empty project + the wizard
        wiz = win.wizard
        assert wiz is not None and wiz.isVisible() and win.project.factors == []
    finally:
        if wiz is not None:
            wiz.close()


def test_full_example_workflow_matches_engine(win, tmp_path):
    reference = engine.example_project()
    ref_fits = engine.fit_all(reference)
    ref_opt = engine.run_optimization(reference, ref_fits)

    assert win.open_example()
    assert win.project.example and len(win.project.worksheet) == 17
    # generate the design again in the worker thread (the wizard's Bitir path), refill the responses
    assert win.generate_design()
    assert win.tasks.wait(120)
    assert all(r["Yield"] is None for r in win.project.worksheet)  # regenerated: measurements cleared
    assert win.page(WorksheetPage).table.rowCount() == 17 and win.current_index == 3
    win.page(WorksheetPage).simulate()
    assert win.project.worksheet == reference.worksheet

    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    assert win.tasks.wait(300), "fit did not finish"
    assert not [m for m in win.messages if m[0] != "Onay"], win.messages
    for name, fr in ref_fits.items():
        np.testing.assert_allclose(win.fits[name].model.coef, fr.model.coef, atol=1e-12)
        assert win.fits[name].model.summary["Q2"] == pytest.approx(fr.model.summary["Q2"], abs=1e-12)
    page = win.page(AnalysisPage)
    assert page.anova_table.rowCount() == 5 and page.coef_table.rowCount() >= 2
    assert page.summary_table.rowCount() == 2

    win.go_to(5)
    win.page(OptimizePage).run_optimize()
    assert win.tasks.wait(300), "optimisation did not finish"
    res = win.opt_result
    for k, v in ref_opt["x_natural"].items():
        assert res["x_natural"][k] == pytest.approx(v, abs=1e-12)
    assert res["monte_carlo"]["probability_of_failure"] == ref_opt["monte_carlo"]["probability_of_failure"]
    opt_page = win.page(OptimizePage)
    assert opt_page.best_table.rowCount() == 3
    assert opt_page.desir_label.text() == f"{ref_opt['desirability']:.2f}"
    assert opt_page.pof_label.text().startswith("%")

    path = tmp_path / "proj" / "ornek.doeproj"
    assert win.save_to(path) and not win.dirty
    saved = win.project.to_dict()
    win.new_project()
    assert win.project.factors == []
    assert win.open_project(str(path))
    assert win.project.to_dict() == saved
    assert win.recent_files()[0] == str(path.resolve())


def test_engine_error_is_a_turkish_message_not_a_crash(win):
    win.project.factors = [{"name": "A", "kind": "continuous", "low": 5, "high": 1}]
    win.generate_design()
    assert win.tasks.wait(60)
    assert win.messages[-1][0] == "Tasarım oluşturulamadı" and "üst değer alt değerden büyük" in win.messages[-1][1]
    win.page(AnalysisPage).run_fit()
    assert win.tasks.wait(60)
    assert win.messages[-1][0] == "Model uydurulamadı"


def test_factor_and_response_editing_renames_worksheet(win):
    assert win.open_example()
    page = win.page(FactorsPage)
    win.go_to(1)
    assert [page.table.horizontalHeaderItem(j).text() for j in range(5)] == ["Ad", "Kısaltma", "Birim", "Tür",
                                                                             "Ayarlar"]
    assert page.table.item(0, 4).text() == "40 – 80" and page.table.item(3, 0).text() == "Ekle..."
    page.table.item(0, 0).setText("Sıcaklık")
    assert win.project.factor_names[0] == "Sıcaklık"
    assert "Sıcaklık" in win.project.worksheet[0] and "Temperature" not in win.project.worksheet[0]
    assert win.dirty and win.fits is None
    page.table.item(1, 4).setText("60 – 20")
    assert "üst değer alt değerden büyük" in page.errors.text()
    rp = win.page(ResponsesPage)
    win.go_to(2)
    rp.table.item(0, 0).setText("Verim")
    assert "Verim" in win.project.goals and "Verim" in win.project.worksheet[0]
    rp.add_row()
    assert win.project.response_names[-1] == "Yanıt3"
    assert all(r["Yanıt3"] is None for r in win.project.worksheet)


def test_worksheet_paste_and_edit(win):
    assert win.open_example()
    win.go_to(3)
    page = win.page(WorksheetPage)
    col = page.columns.index("Yield")
    page.table.setCurrentCell(0, col)
    QGuiApplication.clipboard().setText("1,5\t2\n3\tabc\n")
    page.paste()
    rows = sorted(win.project.worksheet, key=lambda r: r["std_order"])  # displayed by Deney No
    assert rows[0]["Yield"] == 1.5 and rows[0]["Impurity"] == 2.0 and rows[1]["Yield"] == 3.0
    assert win.messages[-1][0] == "Yapıştırma" and "abc" in win.messages[-1][1]
    page.table.item(2, col).setText("")
    assert rows[2]["Yield"] is None


def test_worksheet_import_export(win, tmp_path):
    assert win.open_example()
    page = win.page(WorksheetPage)
    page.export_file(str(tmp_path / "t.xlsx"))
    before = [dict(r) for r in win.project.worksheet]
    for r in win.project.worksheet:
        r["Yield"] = None
    page.import_file(str(tmp_path / "t.xlsx"))
    assert win.project.worksheet == before


def test_project_file_round_trip_through_window(win, tmp_path):
    assert win.open_example()
    win.project.notes = "not: ğüşıöç İ"
    path = tmp_path / "x.doeproj"
    assert win.save_to(path)
    assert Project.load(path).to_dict() == win.project.to_dict()
    (tmp_path / "bad.doeproj").write_text("garbage", encoding="utf-8")
    assert not win.open_project(str(tmp_path / "bad.doeproj"), ask=False)
    assert "okunamadı" in win.messages[-1][1]


def test_charts_have_no_missing_glyphs(win):
    """Turkish labels must render with real glyphs (matplotlib warns on a missing glyph)."""
    assert win.open_example()
    fits = engine.fit_all(win.project)
    res = engine.run_optimization(win.project, fits)
    win.set_fits(fits)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        win.set_opt_result(res)
        for canvas in (win.page(AnalysisPage).sof_canvas, win.page(AnalysisPage).coef_canvas,
                       win.page(AnalysisPage).npp_canvas, win.page(OptimizePage).contour_canvas):
            canvas.draw()
    missing = [str(w.message) for w in caught if "missing from" in str(w.message).lower()]
    assert missing == []


def test_project_data_is_never_rendered_as_rich_text(win):
    """A name like '<img src=x>&<b>' from a project or imported file must show literally."""
    from PySide6.QtCore import Qt

    evil = "<img src=x>&<b>"
    assert win.open_example()
    win.go_to(1)
    page = win.page(FactorsPage)
    page.table.item(0, 0).setText(evil)
    page.table.item(1, 0).setText(evil)  # duplicate: refused, the (plain-text) message quotes it
    assert win.messages[-1][0] == "Ad kullanılamaz" and evil in win.messages[-1][1]
    assert win.project.factor_names[1] == "Time"
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()  # the refused cell shows the old name again
    assert page.table.item(1, 0).text() == "Time"
    page.table.item(0, 4).setText("60 – 20")  # invalid range -> the error label quotes the name
    assert evil in page.errors.text() and page.errors.textFormat() == Qt.PlainText
    page.table.item(0, 4).setText("40 – 80")
    win.go_to(6)
    overview = win.page(NotesPage).overview.text()
    assert "&lt;img src=x&gt;&amp;&lt;b&gt;" in overview and "<img" not in overview
    assert win.page(NotesPage).path_label.textFormat() == Qt.PlainText
    root = win.tree.topLevelItem(0)
    assert root.child(0).child(0).text(0) == evil + " (°C)"  # tree items are plain text
    rp = win.page(ResponsesPage)
    win.go_to(2)
    rp.table.item(0, 0).setText(evil + " Y")  # (the bare name is taken by factor 1)
    win.go_to(3)
    info = win.page(WorksheetPage).info
    assert evil in info.text() and info.textFormat() == Qt.PlainText
    for lab in (win.status_label, win.page(AnalysisPage).status_label, win.page(OptimizePage).pof_label,
                win.page(OptimizePage).contour_note):
        assert lab.textFormat() == Qt.PlainText
    win.status(evil)
    assert win.status_label.text() == evil


def test_untrusted_option_values_in_project_file(win, tmp_path):
    """A design type like '<b>x</b>' in a .doeproj is rejected on load with a Turkish error,
    and the overview escapes the design label even if one slipped into memory."""
    import json

    from PySide6.QtCore import Qt

    assert win.open_example()
    data = win.project.to_dict()
    data["design"]["type"] = "<b>x</b>"
    path = tmp_path / "evil.doeproj"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert not win.open_project(str(path), ask=False)
    title, text = win.messages[-1]
    assert title == "Proje açılamadı" and "geçersiz tasarım türü" in text and "<b>x</b>" in text
    with pytest.raises(Exception, match="geçersiz"):
        Project.from_dict({**data, "design": {**data["design"], "type": "ccd"}, "fit": {"method": "x"}})
    # defence in depth: the overview never renders it even if set directly
    win.project.design["type"] = "<b>x</b>"
    win.go_to(6)
    win.page(NotesPage).refresh()
    overview = win.page(NotesPage).overview.text()
    assert "&lt;b&gt;x&lt;/b&gt;" in overview and "<b>x</b>" not in overview
    assert win.page(NotesPage).overview.textFormat() == Qt.RichText


def test_stale_fit_result_is_dropped_after_an_edit(win):
    """[C1] A fit that finishes after the data changed must not be shown or reused."""
    assert win.open_example() and win.project.fit["refine"]
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    assert not win.editing_enabled()  # editing locked while the job runs
    assert not win.new_project() and win.project.example  # replacing the project is refused
    ws = win.page(WorksheetPage)
    ws.refresh()
    ws.table.item(0, ws.columns.index("Yield")).setText("999")  # edit lands while the fit runs
    assert win.tasks.wait(300)
    assert win.fits is None and win.stale_results == 1
    assert win.editing_enabled()
    win.page(AnalysisPage).run_fit()
    assert win.tasks.wait(300)
    fresh = engine.fit_all(win.project)
    for name, fr in fresh.items():
        np.testing.assert_allclose(win.fits[name].model.coef, fr.model.coef, atol=1e-12)
    # an optimisation overtaken by a goal edit is dropped as well
    win.go_to(5)
    opt = win.page(OptimizePage)
    opt.run_optimize()
    opt.goal_table.item(0, 3).setText("95")
    assert win.tasks.wait(300)
    assert win.opt_result is None and win.stale_results == 2
    opt.run_optimize()
    assert win.tasks.wait(300)
    ref = engine.run_optimization(win.project, fresh)
    assert win.opt_result["desirability"] == pytest.approx(ref["desirability"], abs=1e-12)


def test_stale_design_result_does_not_leak_into_another_project(win):
    """[C1] A design generated for project A must not land in project B."""
    assert win.open_example()
    assert win.generate_design()
    win.set_project(Project(), None)  # bypasses the menu guard on purpose
    assert win.tasks.wait(120)
    assert win.project.worksheet == [] and win.project.factors == [] and win.stale_results == 1



MALFORMED = {
    "name_not_text": lambda d: d.update(name=123),
    "notes_list": lambda d: d.update(notes=["a", "b"]),
    "factor_without_name": lambda d: d["factors"][0].pop("name"),
    "center_points_text": lambda d: d["design"].update(center_points="abc"),
    "design_result_text": lambda d: d.update(design_result="x"),
}


@pytest.mark.parametrize("case", sorted(MALFORMED))
def test_malformed_project_file_gives_turkish_error_and_keeps_project(win, tmp_path, case):
    """[C2] Valid JSON with wrong field types: Turkish message, current project kept."""
    import json

    from doe_gui.app import open_startup_file

    assert win.open_example()
    data = win.project.to_dict()
    MALFORMED[case](data)
    path = tmp_path / f"{case}.doeproj"
    path.write_text(json.dumps(data), encoding="utf-8")
    before = win.project.to_dict()
    assert not win.open_project(str(path), ask=False)
    title, text = win.messages[-1]
    assert title == "Proje açılamadı" and "Proje dosyası bozuk" in text and "Traceback" not in text
    assert win.project.to_dict() == before and win.project.example
    # startup path (double-clicked file before the event loop): no exception, empty project
    fresh = MainWindow(settings=win.settings, interactive=False)
    assert open_startup_file(fresh, [str(path)]) is False
    assert fresh.messages[-1][0] == "Proje açılamadı" and fresh.project.factors == []
    dispose(fresh)



def test_non_numeric_optimizer_cells_are_highlighted_and_block_optimize(win):
    """[N2] Bad goal/limit cells: red highlight, message box, optimisation refused."""
    assert win.open_example()
    win.go_to(5)
    page = win.page(OptimizePage)
    page.goal_table.item(0, 2).setText("yetmiş")
    assert win.messages[-1][0] == "Geçersiz hedef değeri" and "yetmiş" in win.messages[-1][1]
    assert page.goal_table.item(0, 2).background().color().name() == theme.color("bad_bg")
    page.factor_table.item(1, 3).setText("on")
    assert win.messages[-1][0] == "Geçersiz faktör değeri"
    n = len(win.messages)
    page.run_optimize()
    assert not win.tasks.busy and "Kırmızı" in win.messages[n][1]
    page.goal_table.item(0, 2).setText("70")
    page.factor_table.item(1, 3).setText("")
    assert page.goal_table.item(0, 2).background().color().name() != theme.color("bad_bg")  # cleared
    page.run_optimize()
    assert win.tasks.wait(300) and win.opt_result is not None



def _factorial_project(model: str) -> Project:
    p = Project()
    p.factors = [{"name": n, "kind": "continuous", "low": 0, "high": 1} for n in "ABC"]
    p.responses = [{"name": "Y", "unit": ""}]
    p.design.update(type="full_factorial", center_points=0, model=model, randomize=False)
    p.fit.update(model=model, refine=False)
    return p


def test_rank_deficient_model_is_flagged(win):
    """[N3] Quadratic model on an 8-run 2-level factorial: design and analysis warn."""
    win.set_project(_factorial_project("quadratic"), None)
    assert win.generate_design()
    assert win.tasks.wait(60)
    warn = win.page(WorksheetPage).design_warning
    assert win.current_index == 3 and warn.isVisibleTo(win) and "tahmin edilemez" in warn.text()
    for i, r in enumerate(win.project.worksheet):
        r["Y"] = float(i % 3) + r["A"]
    win.mark_dirty()
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    assert win.tasks.wait(60)
    assert win.fits["Y"].model.summary["rank"] < win.fits["Y"].model.summary["n_terms"]
    assert win.messages[-1][0] == "Model uyarısı" and "güvenilmez" in win.messages[-1][1]
    assert win.page(AnalysisPage).warn_label.isVisibleTo(win)
    # an estimable model gives no warning
    win.set_project(_factorial_project("interaction"), None)
    assert win.generate_design()
    assert win.tasks.wait(60)
    assert not win.page(WorksheetPage).design_warning.isVisibleTo(win)



def test_skipped_responses_are_listed(win):
    """[N4] A response without data is skipped (unlike the CLI) and the user is told which."""
    assert win.open_example()
    for r in win.project.worksheet:
        r["Impurity"] = None
    win.mark_dirty()
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    assert win.tasks.wait(300)
    assert set(win.fits) == {"Yield"}
    label = win.page(AnalysisPage).warn_label
    assert label.isVisibleTo(win) and "modellenmedi" in label.text() and "Impurity" in label.text()


def test_startup_does_not_import_heavy_modules():
    """[N5] The main window must appear before matplotlib/scipy/the engine are imported
    (cold start of the frozen app); pages are built on first use."""
    import subprocess
    import sys

    code = ("import os, sys; os.environ['QT_QPA_PLATFORM']='offscreen';"
            "from doe_gui.app import make_app; make_app();"
            "from doe_gui.mainwindow import MainWindow; w = MainWindow();"
            "print(sorted(m for m in ('matplotlib', 'scipy', 'doe', 'openpyxl', 'numpy') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip().splitlines()[-1] == "[]"


def test_worksheet_include_excludes_rows_from_the_fit(win, app):
    """Dahil/Hariç: the row turns grey, the fit leaves it out (== engine on the subset), and the
    change is one undo step."""
    assert win.open_example()
    ws = win.page(WorksheetPage)
    heads = [ws.table.horizontalHeaderItem(j).text() for j in range(ws.table.columnCount())]
    assert heads[:4] == ["Deney No", "Deney Adı", "Çalışma Sırası", "Dahil/Hariç"]
    assert ws.header.roles == {4: "factor_head", 5: "factor_head", 6: "factor_head", 7: "response_head",
                               8: "response_head"}
    assert ws.header.section_colors(4) == (theme.color("factor_head"), theme.color("factor_head_fg"))
    assert ws.header.section_colors(7) == (theme.color("response_head"), theme.color("response_head_fg"))
    assert ws.header.section_colors(1) is None
    combo = ws.table.include_editor(2)   # the delegate's combo box (one click opens it)
    assert combo.currentText() == "Dahil"
    combo.setCurrentIndex(combo.findData(False))
    app.processEvents()
    app.processEvents()
    row = ws.rows[2]
    assert row["include"] is False and win.undo_stack[-1][0] == "Dahil/Hariç" and win.fits is None
    cell = ws.table.item(2, ws.columns.index("Yield"))
    assert cell.background().color().name() == theme.color("excluded")
    assert ws.table.item(3, ws.columns.index("Yield")).background().color().name() != theme.color("excluded")
    assert "1 hariç" in ws.info.text()
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    assert win.tasks.wait(300)
    subset = Project.from_dict(win.project.to_dict())
    subset.worksheet = [r for r in subset.worksheet if r["include"]]
    ref = engine.fit_all(subset)
    for name, fr in ref.items():
        np.testing.assert_allclose(win.fits[name].model.coef, fr.model.coef, atol=1e-12)
        assert len(win.fits[name].observed) == 16
    assert win.undo() and all(r["include"] for r in win.project.worksheet)
    # the exp name is editable, the run columns are not
    ws = win.page(WorksheetPage)
    ws.table.item(0, ws.columns.index("exp_name")).setText("Başlangıç")
    assert ws.rows[0]["exp_name"] == "Başlangıç"
    assert not ws.table.item(0, ws.columns.index("run_order")).flags() & Qt.ItemIsEditable
