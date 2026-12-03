"""Headless GUI tests for linear constraints (1.5): the constraint grid on the Faktörler page
(plain-text names, undo per edit, reasons on disabled buttons), factor renames and removals,
the optimisation page line and the report's constraint section (escaped, the optimum's value
on the boundary), and that an unconstrained project shows none of it."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt  # noqa: E402

from doe_gui import engine, report  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.grids import apply_factor_items  # noqa: E402
from doe_gui.mainwindow import FACTORS, MainWindow  # noqa: E402
from doe_gui.pages.factors_page import FactorsPage  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage  # noqa: E402
from doe_gui.project import MAX_CONSTRAINTS, Project  # noqa: E402

HTML_NAME = "<b>Sıcaklık</b>"


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    w.resize(1400, 900)
    yield w
    dispose(w)


def con_project(constrained: bool = True, a_name: str = "A") -> Project:
    """y = 80 - 5 (a - 0.8)^2 - 4 (b - 0.8)^2 (coded): the maximum (9, 9) is outside A + B <= 10."""
    p = Project()
    p.name = "Kısıtlı"
    p.factors = [{"name": a_name, "abbr": "A", "unit": "", "kind": "continuous", "low": 0, "high": 10},
                 {"name": "B", "abbr": "B", "unit": "", "kind": "continuous", "low": 0, "high": 10},
                 {"name": "K", "abbr": "K", "unit": "", "kind": "categorical", "levels": ["x", "y"]}]
    p.responses = [{"name": "Y", "abbr": "Y", "unit": ""}]
    if constrained:
        p.constraints = [{"coefficients": {a_name: 1.0, "B": 1.0}, "type": "<=", "rhs": 10.0}]
    p.design.update({"type": "d_optimal", "model": "quadratic", "runs": 14, "center_points": 3, "seed": 2})
    engine.apply_design(p, engine.generate_design(p))
    for i, row in enumerate(p.worksheet):
        a, b = (row[a_name] - 5) / 5, (row["B"] - 5) / 5
        row["Y"] = 80 - 5 * (a - 0.8) ** 2 - 4 * (b - 0.8) ** 2 + (0.3 if row["K"] == "y" else 0) \
            + 0.02 * ((i * 3) % 5 - 2)
    p.goals = {"Y": {"goal": "maximize", "low": 60, "target": 100, "high": None, "weight": 1, "critical": False}}
    return p


def _grid(win):
    win.go_to(FACTORS)
    page = win.page(FactorsPage)
    page.refresh()
    return page, page.constraints


def test_grid_shows_constraints_with_plain_text_names(win, app):
    win.set_project(con_project(a_name=HTML_NAME), None)
    page, g = _grid(win)
    t = g.table
    heads = [t.horizontalHeaderItem(j).text() for j in range(t.columnCount())]
    assert heads == [HTML_NAME, "B", "İşaret", "Sınır", "Kısıt"]    # qualitative K has no column
    assert t.item(0, 4).text() == f"{HTML_NAME} + B ≤ 10"
    assert t.cellWidget(0, 2).currentText() == "≤"
    assert g.count.text() == "Kısıtlar: 1" and not g.errors.isVisibleTo(g)


def test_edits_record_undo_and_update_the_text(win, app):
    win.set_project(con_project(), None)
    page, g = _grid(win)
    t = g.table
    t.item(0, 1).setText("2")
    app.processEvents()
    assert win.project.constraints[0]["coefficients"] == {"A": 1.0, "B": 2.0}
    assert t.item(0, 4).text() == "A + 2 × B ≤ 10"
    assert win.undo_stack[-1][0] == "kısıt düzenleme"
    t.cellWidget(0, 2).setCurrentIndex(1)
    app.processEvents()
    assert win.project.constraints[0]["type"] == ">="
    t.item(0, 3).setText("4,5")      # Turkish decimal comma
    app.processEvents()
    assert win.project.constraints[0]["rhs"] == 4.5
    assert g.table.item(0, 4).text() == "A + 2 × B ≥ 4.5"
    win.undo()
    win.undo()
    win.undo()
    assert win.project.constraints == [{"coefficients": {"A": 1.0, "B": 1.0}, "type": "<=", "rhs": 10.0}]
    t = page.constraints.table
    t.item(0, 0).setText("abc")
    app.processEvents()
    assert any("bir sayı değil" in m[1] for m in win.messages)
    assert win.project.constraints[0]["coefficients"]["A"] == 1.0


def test_add_remove_and_disabled_reasons(win, app):
    win.set_project(con_project(constrained=False), None)
    page, g = _grid(win)
    assert not g.remove_btn.isEnabled() and "bir kısıt seçin" in g.remove_btn.toolTip()
    g.add_constraint()
    assert win.project.constraints == [{"coefficients": {}, "type": "<=", "rhs": 0.0}]
    assert win.undo_stack[-1][0] == "kısıt düzenleme"
    assert g.errors.isVisibleTo(g) and "sıfırdan farklı" in g.errors.text()   # until a coefficient is set
    g.table.setCurrentCell(0, 0)
    assert g.remove_btn.isEnabled()
    g.remove_selected()
    assert win.project.constraints == []
    win.project.constraints = [{"coefficients": {"A": 1}, "type": "<=", "rhs": 5}] * MAX_CONSTRAINTS
    g.refresh()
    assert not g.add_btn.isEnabled() and f"En çok {MAX_CONSTRAINTS}" in g.add_btn.toolTip()
    win.project.factors = [f for f in win.project.factors if f["kind"] == "categorical"]
    win.project.constraints = []
    g.refresh()
    assert not g.add_btn.isEnabled() and "nicel faktör" in g.add_btn.toolTip()


def test_factor_rename_removal_and_kind_change_follow(win, app):
    p = con_project()
    items = [dict(f) for f in p.factors]
    items[0]["name"] = "Alfa"
    apply_factor_items(p, items, {"A": "Alfa"})
    assert p.constraints[0]["coefficients"] == {"Alfa": 1.0, "B": 1.0}
    apply_factor_items(p, [items[0], items[2]], {})          # B removed
    assert p.constraints[0]["coefficients"] == {"Alfa": 1.0}
    items[0].update(kind="categorical", levels=["u", "v"])
    apply_factor_items(p, [items[0], items[2]], {})          # Alfa becomes qualitative
    assert p.constraints[0]["coefficients"] == {}
    assert any("sıfırdan farklı" in e for e in p.validate_constraints())


def test_optimum_on_the_boundary_in_page_and_report(win, app):
    p = con_project(a_name=HTML_NAME)
    win.set_project(p, None)
    win.fits = engine.fit_all(p)
    res = engine.run_optimization(p, win.fits)
    lhs = res["x_natural"][HTML_NAME] + res["x_natural"]["B"]
    assert lhs <= 10 + 1e-9 and lhs == pytest.approx(10, abs=1e-3)   # the unconstrained (9, 9) is outside
    win.go_to(5)
    page = win.page(OptimizePage)
    win.set_opt_result(res)
    assert page.constraint_label.isVisibleTo(page)
    assert page.constraint_label.textFormat() == Qt.PlainText
    assert page.constraint_label.text().startswith(f"Kısıtlar optimumda: {HTML_NAME} + B ≤ 10 → 10")
    assert "(sınırda)" in page.constraint_label.text()
    html, _ = report.build_report(p, win.fits, res)
    assert "Kısıtlar (deney bölgesi)" in html
    assert "&lt;b&gt;Sıcaklık&lt;/b&gt; + B ≤ 10" in html and HTML_NAME not in html
    assert "sınırda" in html and "Kısıt dışına düşen simülasyonların oranı" in html


def test_unconstrained_project_shows_no_constraint_output(win, app):
    p = con_project(constrained=False)
    win.set_project(p, None)
    win.fits = engine.fit_all(p)
    res = engine.run_optimization(p, win.fits)
    assert "constraints" not in res and "outside_constraints" not in res["monte_carlo"]
    win.go_to(5)
    page = win.page(OptimizePage)
    win.set_opt_result(res)
    assert not page.constraint_label.isVisibleTo(page)
    html, _ = report.build_report(p, win.fits, res)
    assert "Kısıtlar (deney bölgesi)" not in html and "Kısıt dışına" not in html


def test_section_hidden_without_constraints_and_menu_adds_one(win, app):
    win.set_project(con_project(constrained=False), None)
    page, g = _grid(win)
    assert not page.constraint_section.isVisibleTo(page)       # the Faktörler window looks as in 1.4
    n_undo = len(win.undo_stack)
    assert win.add_constraint()
    assert page.constraint_section.isVisibleTo(page) and len(win.project.constraints) == 1
    assert len(win.undo_stack) == n_undo + 1
    g.table.setCurrentCell(0, 0)
    g.remove_selected()
    assert not page.constraint_section.isVisibleTo(page)
    win.project.factors = [f for f in win.project.factors if f["kind"] == "categorical"]
    assert not win.add_constraint() and "nicel faktör" in win.messages[-1][1]
    assert win.constraint_action.text() == "Deney bölgesi kısıtı ekle"


# --- infeasible-region shading in the contour and sweet-spot plots --------------------------
# A + B <= 10 on A, B in [0, 10]: coded a + b <= 0, so a plot point is outside exactly when
# A + B > 10 (natural units); the edge is the anti-diagonal of the plot.

def _hatched(fig):
    from doe_gui.charts import INFEASIBLE_HATCH

    return [c for ax in fig.axes for c in ax.collections if getattr(c, "hatches", None) == [INFEASIBLE_HATCH]]


def test_infeasible_field_matches_the_constraint_analytically():
    from doe.constraints import TOL, feasible, to_coded

    p = con_project()
    fits = engine.fit_all(p)
    base = engine.held_point(p, None)
    X, Y, *_ = engine.sweet_spot_grid(p, fits, "A", "B", base, n=41)
    V = engine.infeasible_field(p, "A", "B", base, 41)
    assert V.shape == X.shape
    s = X + Y
    off = np.abs(s - 10.0) > 1e-6
    assert np.array_equal((V > 0)[off], (s > 10.0)[off])
    assert (V > 0).any() and (V <= 0).any()
    # linear and continuous: V = (coded a + b) * 5 - 0 - TOL (one constraint, coefficient 1 x half range 5)
    a, b = (X - 5) / 5, (Y - 5) / 5
    assert np.allclose(V, 5 * (a + b) - TOL, atol=1e-12)
    pts = np.column_stack([a.ravel(), b.ravel(), np.full(a.size, base[2])])
    assert np.array_equal((V <= 0).ravel(), feasible(pts, to_coded(engine.factor_set(p), p.constraints)))


def test_infeasible_field_none_without_constraints():
    p = con_project(constrained=False)
    assert engine.infeasible_field(p, "A", "B", engine.held_point(p, None), 11) is None


def test_a_constraint_off_the_axes_uses_the_held_value():
    """A plot of B x C holds A: the constraint A <= 4 is violated at every plot point when A is
    held at 5, and at none when A is held at 3."""
    p = con_project(constrained=False)
    p.factors.append({"name": "C", "abbr": "C", "unit": "", "kind": "continuous", "low": 0, "high": 10})
    p.constraints = [{"coefficients": {"A": 1.0}, "type": "<=", "rhs": 4.0}]
    held5 = engine.held_point(p, None, {"A": 5})
    held3 = engine.held_point(p, None, {"A": 3})
    assert (engine.infeasible_field(p, "B", "C", held5, 11) > 0).all()
    assert (engine.infeasible_field(p, "B", "C", held3, 11) <= 0).all()


def test_charts_hatch_exactly_the_infeasible_part():
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from doe_gui import charts, texts, theme

    g = np.linspace(0, 10, 41)
    X, Y = np.meshgrid(g, g)
    V = (X + Y - 10.0) / 5.0
    Z = X * Y
    for th in sorted(theme.CHARTS):   # "dark" on screen, "print" in the report
        for draw in (lambda f: charts.contour(f, X, Y, Z, "A", "B", "t", (5, 5), infeasible=V),
                     lambda f: charts.sweet_spot(f, X, Y, np.zeros_like(Z, dtype=int), 1, "A", "B", "t", (5, 5),
                                                 infeasible=V)):
            fig = Figure(figsize=(5, 4), layout="constrained")
            fig.doe_theme = th
            FigureCanvasAgg(fig)
            draw(fig)
            shade = _hatched(fig)
            assert len(shade) == 1
            paths = shade[0].get_paths()
            inside = lambda x, y: any(pth.contains_point((x, y)) for pth in paths)  # noqa: E731
            assert inside(9, 9) and inside(6, 5) and not inside(1, 1) and not inside(4, 5)
            st = theme.CHARTS[th]
            assert tuple(shade[0].get_edgecolor()[0][:3]) == pytest.approx(
                tuple(int(st["infeasible_edge"][i:i + 2], 16) / 255 for i in (1, 3, 5)))
            labels = [t.get_text() for lg in fig.legends + [a.get_legend() for a in fig.axes if a.get_legend()]
                      for t in lg.get_texts()]
            assert texts.INFEASIBLE_LABEL in labels


def test_charts_without_shading_are_unchanged():
    """No constraints (None) and a constraint that cuts nothing (V <= 0 everywhere) draw the same
    PNG as the call without the argument."""
    from doe_gui import charts

    g = np.linspace(0, 10, 21)
    X, Y = np.meshgrid(g, g)
    Z = X * Y
    plain = charts.figure_png(charts.contour, X, Y, Z, "A", "B", "t", (5, 5))
    assert charts.figure_png(charts.contour, X, Y, Z, "A", "B", "t", (5, 5), infeasible=None) == plain
    assert charts.figure_png(charts.contour, X, Y, Z, "A", "B", "t", (5, 5), infeasible=X + Y - 30) == plain
    cls = (X > 5).astype(int)
    plain = charts.figure_png(charts.sweet_spot, X, Y, cls, 2, "A", "B", "t", (5, 5))
    assert charts.figure_png(charts.sweet_spot, X, Y, cls, 2, "A", "B", "t", (5, 5), infeasible=X - 99) == plain


def test_infeasible_colours_are_visible_in_every_theme():
    """Hatch and edge line against the chart background and against the wash: 3:1 (WCAG 1.4.11,
    graphical objects)."""
    from doe_gui import theme

    for name, st in theme.CHARTS.items():
        assert theme.contrast_ratio(st["infeasible_edge"], st["bg"]) >= 3.0, name
        assert theme.contrast_ratio(st["infeasible_edge"], st["infeasible"]) >= 3.0, name
        assert 0.3 <= st["infeasible_alpha"] <= 0.9, name


def test_page_and_report_explain_the_shading(win, app, monkeypatch):
    from doe_gui import charts, texts

    drawn = []
    real_png = charts.figure_png

    def spy(func, *args, **kwargs):
        drawn.append((func.__name__, kwargs.get("infeasible")))
        return real_png(func, *args, **kwargs)

    monkeypatch.setattr(charts, "figure_png", spy)

    p = con_project()
    win.set_project(p, None)
    win.fits = engine.fit_all(p)
    res = engine.run_optimization(p, win.fits)
    win.go_to(5)
    page = win.page(OptimizePage)
    win.set_opt_result(res)
    page.c_x.setCurrentText("A")
    page.c_y.setCurrentText("B")
    page.draw_contour()
    assert texts.INFEASIBLE_NOTE in page.contour_note.text()
    assert texts.INFEASIBLE_NOTE in page.sweet_note.text()
    assert len(_hatched(page.contour_canvas.figure)) == 1 and len(_hatched(page.sweet_canvas.figure)) == 1
    html, _ = report.build_report(p, win.fits, res, {"fx": "A", "fy": "B"})
    assert html.count("Taralı alan proje kısıtlarının dışında") == 2   # contour note and sweet-spot note
    shaded = {name for name, V in drawn if V is not None and (V > 0).any()}
    assert shaded == {"contour", "sweet_spot"}                          # the report's charts are shaded too
    # held values that put the whole plot outside get their own sentence; nothing outside: none
    assert report._shade_note(np.ones((3, 3))) == " " + texts.INFEASIBLE_ALL_NOTE
    assert report._shade_note(np.array([[1.0, -1.0]])) == " " + texts.INFEASIBLE_NOTE
    assert report._shade_note(-np.ones((3, 3))) == "" and report._shade_note(None) == ""


def test_unconstrained_page_and_report_have_no_shading(win, app):
    from doe_gui import texts

    p = con_project(constrained=False)
    win.set_project(p, None)
    win.fits = engine.fit_all(p)
    res = engine.run_optimization(p, win.fits)
    win.go_to(5)
    page = win.page(OptimizePage)
    win.set_opt_result(res)
    page.draw_contour()
    assert "Taralı" not in page.contour_note.text() and "Taralı" not in page.sweet_note.text()
    assert not _hatched(page.contour_canvas.figure) and not _hatched(page.sweet_canvas.figure)
    html, _ = report.build_report(p, win.fits, res)
    assert "Taralı alan" not in html and texts.INFEASIBLE_ALL_NOTE not in html


def test_invalid_constraints_still_draw_and_say_why(win, app):
    from doe_gui import texts

    p = con_project()
    win.set_project(p, None)
    win.fits = engine.fit_all(p)
    res = engine.run_optimization(p, win.fits)
    win.go_to(5)
    page = win.page(OptimizePage)
    win.set_opt_result(res)
    p.constraints = [{"coefficients": {"Gone": 1.0}, "type": "<=", "rhs": 1.0}]   # factor removed meanwhile
    page.draw_contour()
    assert texts.INFEASIBLE_ERROR_NOTE in page.contour_note.text()
    assert not _hatched(page.contour_canvas.figure) and page.contour_canvas.figure.axes
    html, _ = report.build_report(p, win.fits, res)
    assert "Taralı alan" not in html
