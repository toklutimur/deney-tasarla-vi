"""Small windows and long names (QA cycle 2, defects D6, D7).

* D6: at 1024 x 700 the main window fits (no page forces it wider), the Proje tree keeps a
  readable width, the primary buttons of Analiz and Optimizasyon are on screen without
  scrolling, and the Uyum özeti legend never covers the response names.
* D7: 65-character factor / response names do not squeeze the Optimizasyon panes (both keep
  their minimum width at 1400 x 900), name columns and combo boxes are capped (full name in the
  tooltip), and chart labels are shortened in the middle."""

import html
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QRect, QSettings  # noqa: E402
from PySide6.QtWidgets import QBoxLayout  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe_gui import charts, engine  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.grids import apply_factor_items, apply_response_items  # noqa: E402
from doe_gui.mainwindow import TREE_MIN_WIDTH, MainWindow  # noqa: E402
from doe_gui.pages.analysis_page import AnalysisPage  # noqa: E402
from doe_gui.pages.base import NAME_COL_MAX, NAME_COMBO_MAX  # noqa: E402
from doe_gui.pages.optimize_page import LEFT_MIN, RIGHT_MIN, OptimizePage  # noqa: E402

LF = "Sıcaklık İç Ortam Ölçümü Çok Uzun Bir Faktör Adı Denemesi ığüşöç İlı"
LR = "Verim Oranı Çok Uzun Yanıt Adı İçin Bir Deneme ĞÜŞİÖÇ ğüşıöç"


@pytest.fixture(scope="module")
def app():
    return make_app()


def _settle(app, n=25):
    for _ in range(n):
        app.processEvents()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.project = engine.example_project()
    engine.simulate_example_responses(w.project)
    w.refresh_all()
    w.show()
    w.resize(1400, 900)
    yield w
    dispose(w)


def _fit_and_optimize(w, app):
    w.go_to(4)
    w.page(AnalysisPage).run_fit()
    w.tasks.wait(120)
    w.go_to(5)
    w.page(OptimizePage).run_optimize()
    w.tasks.wait(300)
    _settle(app)


def _long_names(p):
    items = [dict(f) for f in p.factors]
    old = items[0]["name"]
    items[0]["name"] = LF
    apply_factor_items(p, items, {old: LF})
    items = [dict(r) for r in p.responses]
    old = items[0]["name"]
    items[0]["name"] = LR
    apply_response_items(p, items, {old: LR})


def _fully_visible(w, widget) -> bool:
    vp = w.mdi.viewport()
    area = QRect(vp.mapTo(w, QPoint(0, 0)), vp.size())
    r = QRect(widget.mapTo(w, QPoint(0, 0)), widget.size())
    return widget.isVisible() and area.contains(r) and widget.visibleRegion().boundingRect().size() == widget.size()


@pytest.mark.parametrize("long", [False, True])
def test_every_page_fits_1024x700(win, app, long):
    if long:
        _long_names(win.project)
        win.refresh_all()
    _fit_and_optimize(win, app)
    win.resize(1024, 700)
    for i in range(7):
        win.go_to(i)
        _settle(app)
        assert win.width() <= 1024 and win.height() <= 700, (i, win.size())
        assert win.tree.width() >= TREE_MIN_WIDTH
    win.go_to(4)
    _settle(app)
    ap = win.page(AnalysisPage)
    assert _fully_visible(win, ap.fit_btn) and _fully_visible(win, ap.report_btn)
    win.go_to(5)
    _settle(app)
    op = win.page(OptimizePage)
    assert _fully_visible(win, op.opt_btn)
    assert op.result_tables.direction() == QBoxLayout.TopToBottom   # narrow Sonuç box: stacked
    assert _fully_visible(win, op.next_btn)   # 'Sonraki adım' bar outside the page scroll


def test_long_names_keep_optimize_panes_readable_at_1400(win, app):
    _long_names(win.project)
    win.refresh_all()
    _fit_and_optimize(win, app)
    op = win.page(OptimizePage)
    left, right = op.split.sizes()
    assert left >= LEFT_MIN and right >= RIGHT_MIN
    assert op.result_tables.direction() == QBoxLayout.LeftToRight   # wide enough: side by side
    assert op.opt_btn.width() >= op.opt_btn.sizeHint().width()        # text not cut
    for combo in (op.c_resp, op.c_x):
        assert combo.width() <= NAME_COMBO_MAX and combo.minimumSizeHint().width() < 250   # not sized by a name
    assert win.page(AnalysisPage).resp_combo.width() <= NAME_COMBO_MAX
    assert op.goal_table.columnWidth(0) <= NAME_COL_MAX
    tip = op.goal_table.item(0, 0).toolTip()
    assert html.escape(LR) in tip
    assert op.factor_table.columnWidth(0) <= NAME_COL_MAX


def test_tree_cannot_be_squeezed(win, app):
    win.splitter.setSizes([10, 2000])
    _settle(app)
    assert win.tree.width() >= TREE_MIN_WIDTH - 2


def test_short_keeps_both_ends():
    s = charts.short(LF)
    assert len(s) == charts.LABEL_CHARS and s.startswith("Sıcaklık İç") and s.endswith("İlı") and "…" in s
    assert charts.short("Yield (%)") == "Yield (%)"
    a, b = charts.short(LF + " A", 22), charts.short(LF + " B", 22)
    assert a != b


def _fake_fits(names):
    class M:
        summary = {"R2": 0.9, "Q2": 0.8, "model_validity": 0.7, "reproducibility": 0.95}

    class F:
        model = M()

    return {n: F() for n in names}


@pytest.mark.parametrize("width", [3.6, 6.5])
def test_summary_legend_never_covers_response_names(width):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(width, 2.2), dpi=100, layout="constrained")
    fig.doe_theme = "print"
    FigureCanvasAgg(fig)
    charts.summary_of_fit(fig, _fake_fits(["Yield", "Impurity", LR]))
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    assert fig.legends and not fig.axes[0].get_legend()
    leg = fig.legends[0].get_window_extent(r)
    ticks = [t.get_window_extent(r) for t in fig.axes[0].get_xticklabels() if t.get_text()]
    assert all(not leg.overlaps(t) for t in ticks)
    assert leg.x0 >= -1 and leg.x1 <= fig.bbox.width + 1        # not cut at the sides
    assert max(len(t.get_text()) for t in fig.axes[0].get_xticklabels()) <= charts.TICK_CHARS


def test_worksheet_long_name_column_is_capped(win, app):
    from doe_gui.pages.worksheet_page import WorksheetPage

    _long_names(win.project)
    win.refresh_all()
    win.go_to(3)
    _settle(app)
    ws = win.page(WorksheetPage)
    j = ws.columns.index(LF)
    assert ws.table.columnWidth(j) <= NAME_COL_MAX
    assert html.escape(LF) in ws.table.horizontalHeaderItem(j).toolTip()
