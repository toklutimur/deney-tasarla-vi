"""A first-time user, from scratch, without the example, only through widgets:

start screen -> design wizard (objective, 2 responses, 2 continuous + 1 categorical factor typed
into the grids, the recommended design) -> Bitir -> measurements typed in (some missing) -> fit
-> goals -> optimise -> save -> reopen -> fit + optimise again -> report. Every number must equal
the engine's, and every guidance element (next step, disabled-with-reason, defaults) must say
the right thing at each point.
"""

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
from doe_gui.pages.analysis_page import AnalysisPage  # noqa: E402
from doe_gui.pages.optimize_page import OptimizePage  # noqa: E402
from doe_gui.pages.worksheet_page import WorksheetPage  # noqa: E402
from doe_gui.project import Project  # noqa: E402

FACTORS = [("Sıcaklık", "°C", "40 – 80"), ("Süre", "dk", "10 - 30")]


def lab(T, t, k):
    """A made-up laboratory: smooth in T and t, the categorical level shifts both responses."""
    verim = 50 + 0.4 * T + 0.6 * t - 0.004 * (T - 62) ** 2 - 0.01 * (t - 24) ** 2 + (3.0 if k == "K1" else 0.0)
    maliyet = 10 + 0.05 * T + 0.12 * t + (1.5 if k == "K2" else 0.0)
    return round(verim, 3), round(maliyet, 3)


@pytest.fixture(scope="module")
def app():
    return make_app()


def _set(app, table, r, c, text):
    table.item(r, c).setText(text)
    app.processEvents()


def test_novice_from_scratch(app, tmp_path):
    win = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    win.resize(1400, 900)
    try:
        _flow(app, win, tmp_path)
    finally:
        dispose(win)


def _flow(app, win, tmp_path):
    from doe_gui.start_page import StartPage

    # 1. the start screen: the first action is the wizard tile, the next step says so
    sp = win.page(StartPage)
    assert win.current_index == 0 and "sihirbaz" in sp.next_label.text()
    assert not win.report_action.isEnabled() and "faktör" in win.report_reason()
    sp.tiles["wizard"].click()
    wiz = win.wizard
    assert wiz is not None and wiz.isVisible()

    # 2. objective, two responses typed into the 'Ekle...' row
    wiz.tiles["rsm"].click()
    assert wiz.next()
    rg = wiz.responses
    assert not rg.remove_btn.isEnabled() and "seçin" in rg.remove_btn.toolTip()
    for name, unit in (("Verim", "%"), ("Maliyet", "TL")):
        n = rg.table.rowCount() - 1
        _set(app, rg.table, n, 0, name)
        app.processEvents()
        _set(app, rg.table, n, 2, unit)
    assert wiz.project.response_names == ["Verim", "Maliyet"]
    assert wiz.next()

    # 3. two continuous factors and one categorical
    fg = wiz.factors
    for name, unit, settings in FACTORS:
        n = fg.table.rowCount() - 1
        _set(app, fg.table, n, 0, name)
        app.processEvents()
        _set(app, fg.table, n, 2, unit)
        _set(app, fg.table, n, 4, settings)
    n = fg.table.rowCount() - 1
    _set(app, fg.table, n, 0, "Katalizör")
    app.processEvents()
    kind = fg.table.cellWidget(2, 3)
    kind.setCurrentIndex(kind.findData("categorical"))
    app.processEvents()
    app.processEvents()
    assert wiz.project.factors[2]["levels"] == ["A", "B"] and "low" not in wiz.project.factors[2]  # usable default levels
    _set(app, fg.table, 2, 4, "K1, K2")
    assert fg.errors.text() == "" and wiz.project.validate_factors() == [] and not win.messages, win.messages

    # 4. the design: a CCD cannot take a categorical factor -> D-Optimal is recommended, the CCDs
    #    are listed as not applicable (no dead end)
    assert wiz.next()
    assert win.tasks.wait(300)
    res = wiz.candidates
    assert res["recommended"] == "d_optimal" and wiz.selected_key == "d_optimal"
    assert {s["key"] for s in res["skipped"]} == {"ccf", "ccc", "bbd"}
    terms = engine.model_term_count(wiz.project, "quadratic")
    assert wiz.candidate()["total_runs"] == terms + 3 + 3
    assert wiz.next()
    assert wiz.finish_btn.isEnabled()
    wiz.finish_btn.click()
    assert win.tasks.wait(300)
    p = win.project
    assert len(p.worksheet) == terms + 3 + 3 and not win.messages, win.messages
    assert p.fit["model"] == "quadratic" and win.undo_stack[-1][0] == "Tasarım sihirbazı"
    ws = win.page(WorksheetPage)
    assert win.current_index == 3  # the worksheet opened by itself
    assert "yeşil" in ws.next_label.text()

    # 5. measurements typed in, two Maliyet values missing
    cv, cm = ws.columns.index("Verim"), ws.columns.index("Maliyet")
    for i, row in enumerate(list(ws.rows)):
        verim, maliyet = lab(row["Sıcaklık"], row["Süre"], row["Katalizör"])
        _set(app, ws.table, i, cv, f"{verim}".replace(".", ","))  # Turkish decimal comma
        if i not in (2, 5):
            _set(app, ws.table, i, cm, str(maliyet))
    assert p.numeric_count("Verim") == len(p.worksheet) and p.numeric_count("Maliyet") == len(p.worksheet) - 2
    assert not win.messages
    assert "Modeli uydur" in ws.next_label.text()

    # 6. fit: GUI numbers == engine numbers
    ws.next_btn.click()
    ap = win.page(AnalysisPage)
    assert ap.fit_btn.isEnabled()
    ap.fit_btn.click()
    assert win.tasks.wait(300)
    # QA4: with two Maliyet values missing, one run of the D-optimal design has leverage 1 for
    # Maliyet: left out, it cannot be predicted from the others, so Q2 is undefined (not a
    # coding-dependent number) and the one warning says so
    assert [m[0] for m in win.messages] == ["Model uyarısı"], win.messages
    assert "Maliyet: Q2 tanımsız" in win.messages[0][1] and "Verim" not in win.messages[0][1]
    assert max(win.fits["Maliyet"].model.leverage) == pytest.approx(1.0)
    assert np.isnan(win.fits["Maliyet"].model.summary["Q2"]) and np.isfinite(win.fits["Verim"].model.summary["Q2"])
    win.messages.clear()
    ref = engine.fit_all(Project.from_dict(p.to_dict()))
    for name, fr in ref.items():
        np.testing.assert_allclose(win.fits[name].model.coef, fr.model.coef, atol=1e-12)
    assert win.fits["Maliyet"].model.summary["n"] == len(p.worksheet) - 2
    assert "amaç seçin" in ap.next_label.text()

    # 7. goals: optimise is disabled until a goal is chosen; choosing one suggests limits
    ap.next_btn.click()
    op = win.page(OptimizePage)
    assert not op.opt_btn.isEnabled() and "Amaç" in op.opt_reason.text()
    for row, goal in ((0, "maximize"), (1, "minimize")):
        combo = op.goal_table.cellWidget(row, 1)
        combo.setCurrentIndex(combo.findData(goal))
    verims, maliyets = p.numeric_values("Verim"), p.numeric_values("Maliyet")
    assert p.goals["Verim"]["low"] == pytest.approx(min(verims), rel=1e-3)
    assert p.goals["Verim"]["target"] == pytest.approx(max(verims), rel=1e-3)
    assert p.goals["Maliyet"]["high"] == pytest.approx(max(maliyets), rel=1e-3)
    assert not win.messages and op.opt_btn.isEnabled()
    op.opt_btn.click()
    assert win.tasks.wait(300)
    assert not win.messages, win.messages
    res = win.opt_result
    ref_opt = engine.run_optimization(Project.from_dict(p.to_dict()), win.fits)
    for k, v in ref_opt["x_natural"].items():
        assert res["x_natural"][k] == (v if isinstance(v, str) else pytest.approx(v, abs=1e-12))
    assert res["desirability"] == pytest.approx(ref_opt["desirability"], abs=1e-12)
    assert "Sonuçlar hazır" in op.next_label.text() and op.next_btn.text().startswith("Rapor")
    op.plot_tabs.setCurrentIndex(1)
    assert op.sweet_canvas.figure.axes and op.sweet_canvas.figure.legends
    desirability = res["desirability"]

    # 8. save, reopen, redo the two clicks, report
    path = tmp_path / "ilk proje.doeproj"
    assert win.save_to(path)
    saved = p.to_dict()
    assert win.new_project()
    assert win.open_project(str(path))
    assert win.project.to_dict() == saved and win.fits is None
    win.go_to(4)
    assert "Modeli uydur" in win.page(AnalysisPage).next_label.text()
    win.page(AnalysisPage).fit_btn.click()
    assert win.tasks.wait(300)
    win.go_to(5)
    win.page(OptimizePage).opt_btn.click()
    assert win.tasks.wait(300)
    assert win.opt_result["desirability"] == pytest.approx(desirability, abs=1e-12)
    for suffix in ("pdf", "html"):
        out = tmp_path / f"rapor.{suffix}"
        assert win.export_report(out) and win.tasks.wait(300)
        assert win.last_report == out and out.stat().st_size > 20_000
    html = (tmp_path / "rapor.html").read_text(encoding="utf-8")
    assert "Katalizör" in html and "K1" in html and f"{desirability:.2f}" in html
    assert "Maliyet: Q2 tanımsız" in html   # the report carries the model warning too
    assert [m[0] for m in win.messages] == ["Model uyarısı"], win.messages   # the refit's (step 6)
