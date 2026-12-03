"""Help: Turkish tooltips on every metric and option, a '?' / F1 help panel per page."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402

from doe_gui import engine  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import PAGE_CLASSES, MainWindow  # noqa: E402
from doe_gui.pages.analysis_page import AnalysisPage  # noqa: E402
from doe_gui.pages.base import set_reason  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage  # noqa: E402
from doe_gui.texts import PAGE_HELP, TIPS  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    w.resize(1400, 900)
    yield w
    dispose(w)


def _good(tip: str) -> bool:
    return "İyi değer:" in tip and len(tip) > 60


def test_every_tip_says_what_it_means_and_what_is_good():
    assert all(_good(t) for t in TIPS.values())


def test_metric_and_option_widgets_have_tooltips(win):
    assert win.open_example()
    fits = engine.fit_all(win.project)
    win.set_fits(fits)
    win.set_opt_result(engine.run_optimization(win.project, fits))
    win.go_to(4)
    ap = win.page(AnalysisPage)
    headers = {ap.summary_table.horizontalHeaderItem(j).text(): ap.summary_table.horizontalHeaderItem(j).toolTip()
               for j in range(ap.summary_table.columnCount())}
    for col, key in (("R2", "r2"), ("Q2", "q2"), ("Model geçerliliği", "validity"),
                     ("Tekrarlanabilirlik", "reproducibility"), ("Koşul sayısı", "condition")):
        assert headers[col] == TIPS[key]
    assert TIPS["q2"] in ap.sof_canvas.toolTip()
    for w, key in ((ap.method_combo, "method"), (ap.cv_combo, "cv"), (ap.refine_check, "refine"),
                   (ap.model_combo, "model")):
        assert w.toolTip() == TIPS[key]

    # the wizard: every comparison column, option and tile explains itself
    wiz = win.open_wizard()
    try:
        assert all(len(wiz.tiles[k].toolTip()) > 5 for k in wiz.tiles)
        wiz.go_step(3)
        assert win.tasks.wait(60)
        for j in range(wiz.table.columnCount()):
            assert len(wiz.table.headerItem().toolTip(j)) > 20
        for w in (wiz.max_runs, wiz.min_df, wiz.center_spin, wiz.rep_spin, wiz.model_combo):
            assert len(w.toolTip()) > 30
        grid = wiz.factors
        for j in range(grid.table.columnCount()):
            assert grid.table.horizontalHeaderItem(j).toolTip().startswith("<p><b>")
        assert len(wiz.design_info.text()) > 60  # the selected design is described
        assert wiz.help_btn.text() == "Yardım"
        wiz.help_btn.click()
        assert wiz.help_panel.isVisibleTo(wiz) and "Tasarım seç" in wiz.help_text.toPlainText()
    finally:
        wiz.close()

    win.go_to(5)
    op = win.page(OptimizePage)
    gh = {op.goal_table.horizontalHeaderItem(j).text(): op.goal_table.horizontalHeaderItem(j).toolTip()
          for j in range(op.goal_table.columnCount())}
    for col, key in (("Amaç", "goal"), ("Alt sınır", "low"), ("Hedef", "target"), ("Üst sınır", "high"),
                     ("Ağırlık", "weight"), ("Kritik", "critical")):
        assert gh[col] == TIPS[key]
    fh = {op.factor_table.horizontalHeaderItem(j).text(): op.factor_table.horizontalHeaderItem(j).toolTip()
          for j in range(op.factor_table.columnCount())}
    assert fh["MC dağılımı"] == TIPS["mc_dist"] and fh["Parametre"] == TIPS["mc_param"]
    for w, key in ((op.desir_label, "desirability"), (op.pof_label, "pof"), (op.mc_check, "mc_enabled"),
                   (op.mc_n, "mc_n"), (op.mc_seed, "mc_seed"), (op.noise_check, "mc_noise"),
                   (op.sweet_canvas, "sweet_spot")):
        assert w.toolTip() == TIPS[key]


def test_help_button_and_f1_open_page_help(win, app):
    win.show()  # scroll ranges are only laid out for a shown window
    for i, (_, cls) in enumerate(PAGE_CLASSES):
        assert len(PAGE_HELP[cls]) > 100
        win.go_to(i)
        page = win.pages[i]
        assert not page.help_panel.isVisibleTo(win)
        win.page_help_action.trigger()  # F1
        app.processEvents()
        assert page.help_panel.isVisibleTo(win) and page.help_btn.isChecked()
        assert page.help_text.toPlainText().strip()
        # [N3] sized to its content (no scrolling at 1400x900), never more than 40 % of the page
        assert page.help_text.verticalScrollBar().maximum() == 0, type(page).__name__
        assert page.help_text.height() <= 0.4 * page.height() + 1
        page.help_btn.click()  # '?' closes it again
        assert not page.help_panel.isVisibleTo(win)
    assert win.page_help_action.shortcut().toString() == "F1"


def test_disabled_reason_tooltip_never_renders_project_text(app):
    from PySide6.QtWidgets import QPushButton

    b = QPushButton()
    set_reason(b, None, "'<img src=x>' faktörü hatalı")
    assert not b.isEnabled() and "&lt;img src=x&gt;" in b.toolTip() and "<img" not in b.toolTip()
    set_reason(b, None, None, "tamam")
    assert b.isEnabled() and b.toolTip() == "tamam"
