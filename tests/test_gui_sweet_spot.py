"""Sweet spot: classification on a model with a known answer, and the Optimizasyon tab."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402

from doe_gui import engine  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage, default_limits  # noqa: E402
from doe_gui.project import Project  # noqa: E402


def known_project() -> Project:
    """Y1 = 10 + A and Y2 = 10 + B exactly (natural = coded: ranges -1..1), C has no effect.
    Goals: Y1 >= 10.25 (maximize), Y2 <= 9.75 (minimize). So Y1's goal holds where A >= 0.25
    and Y2's where B <= -0.25, whatever C is."""
    p = Project()
    p.factors = [{"name": n, "kind": "continuous", "low": -1, "high": 1} for n in "ABC"]
    p.responses = [{"name": "Y1", "unit": ""}, {"name": "Y2", "unit": ""}]
    p.design.update(type="full_factorial", model="linear", center_points=3, randomize=False)
    p.fit.update(model="linear", refine=False)
    engine.apply_design(p, engine.generate_design(p))
    for r in p.worksheet:
        r["Y1"], r["Y2"] = 10.0 + r["A"], 10.0 + r["B"]
    p.goals = {"Y1": {"goal": "maximize", "low": 10.25, "target": 11.0, "weight": 1.0, "critical": False},
               "Y2": {"goal": "minimize", "target": 9.0, "high": 9.75, "weight": 1.0, "critical": False}}
    return p


def test_classification_on_a_known_model():
    p = known_project()
    fits = engine.fit_all(p)
    base = engine.held_point(p, None, {"C": 0.7})
    X, Y, met, classes, n_goals = engine.sweet_spot_grid(p, fits, "A", "B", base)
    assert n_goals == 2 and X.shape == (101, 101)
    expected = (X >= 0.25).astype(int) + (Y <= -0.25).astype(int)  # no grid point on a boundary
    np.testing.assert_array_equal(met, expected)
    np.testing.assert_array_equal(classes == engine.SWEET_ALL, (X >= 0.25) & (Y <= -0.25))
    np.testing.assert_array_equal(classes == engine.SWEET_NONE, (X < 0.25) & (Y > -0.25))
    shares = [float((classes == k).mean()) for k in (engine.SWEET_NONE, engine.SWEET_SOME, engine.SWEET_ALL)]
    assert all(s > 0.1 for s in shares)
    # a target goal counts low <= y <= high
    p.goals["Y1"] = {"goal": "target", "low": 9.55, "target": 10.0, "high": 10.45, "weight": 1.0}
    p.goals["Y2"] = {"goal": "none"}
    _, _, met, classes, n = engine.sweet_spot_grid(p, fits, "A", "B", base)
    assert n == 1
    np.testing.assert_array_equal(met == 1, (np.abs(X) <= 0.45))


def test_held_point_values_and_errors():
    p = known_project()
    assert engine.held_point(p, None, {}).tolist() == [0.0, 0.0, 0.0]
    assert engine.held_point(p, {"x_coded": [0.1, 0.2, 0.3]}, {"C": "-0,5"}).tolist() == [0.1, 0.2, -0.5]
    with pytest.raises(engine.EngineInputError, match="sayı değil"):
        engine.held_point(p, None, {"C": "abc"})
    fits = engine.fit_all(p)
    with pytest.raises(engine.EngineInputError, match="iki farklı"):
        engine.sweet_spot_grid(p, fits, "A", "A", [0, 0, 0])
    p.factors[2] = {"name": "C", "kind": "categorical", "low": "x", "high": "y"}
    with pytest.raises(engine.EngineInputError, match="sürekli"):
        engine.sweet_spot_grid(p, fits, "A", "C", [0, 0, -1])


def test_default_limits_from_measurements():
    vals = [61.53, 80.86, 74.27]
    assert default_limits(vals, "maximize") == {"low": 61.53, "target": 80.86}
    assert default_limits(vals, "minimize") == {"target": 61.53, "high": 80.86}
    d = default_limits(vals, "target")
    assert d["low"] < d["target"] < d["high"]
    assert default_limits([1.0], "maximize") == {} and default_limits([2.0, 2.0], "minimize") == {}


@pytest.fixture(scope="module")
def app():
    return make_app()


def test_sweet_spot_tab_draws_with_turkish_legend(app, tmp_path):
    win = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    try:
        win.set_project(known_project(), None)
        win.set_fits(engine.fit_all(win.project))
        win.go_to(5)
        page = win.page(OptimizePage)
        page.c_x.setCurrentText("A")
        page.c_y.setCurrentText("B")
        page.draw_sweet_spot()
        legend = [t.get_text() for t in page.sweet_canvas.figure.legends[0].get_texts()]
        assert legend[0] == "Hiçbir hedef karşılanmıyor"
        assert legend[1].startswith("Bazı hedefler karşılanıyor") and "sweet spot" in legend[2]
        assert page.held_table.rowCount() == 1  # C, the factor not on the axes
        page.held_table.item(0, 1).setText("0,5")
        assert page.held == {"C": "0,5"} and "C = 0.5" in page.sweet_note.text()
        page.held_table.item(0, 1).setText("abc")  # bad value: message in the plot, no dialog
        assert not win.messages
    finally:
        dispose(win)
