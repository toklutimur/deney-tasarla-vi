"""``DeneyTasarlaVi.exe --selftest OUT.json``: prove a (frozen) build works.

Runs the example workflow twice inside the running build:

1. through the GUI (hidden main window): open the example, fit, optimise,
   render the window to ``OUT.png``; the design wizard's candidate comparison
   (``engine.candidate_designs``);
2. through the CLI functions (``doe.cli.cmd_design/cmd_designs/cmd_fit/cmd_optimize``)
   on the bundled ``examples/*.json``;

then checks that both give the same coefficients and optimum (also for a 3-level qualitative
factor and for a constrained D-optimal study whose optimum lies on the constraint), that a project
saved to ``.doeproj`` reloads identically, and writes everything to OUT.json.
Exit code 0 only if every check passed. Frozen builds tend to miss data files
(``doe/design/ff_table.json``) and hidden imports; both paths touch them.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import time
import traceback
from pathlib import Path


DESIGNS_OPTIONS = {"center_points": 3}


def _close(a, b, tol=1e-9) -> bool:
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and math.isclose(a, b, rel_tol=0, abs_tol=tol)


def _cli_workflow(tmp: Path) -> dict:
    import importlib.util

    from doe import cli
    from doe_gui.resources import examples_dir

    ex = examples_dir()
    cli.cmd_design(argparse.Namespace(config=str(ex / "design.json"), out=str(tmp / "cli" / "design.csv"),
                                      info=str(tmp / "cli" / "design_info.json")))
    spec = importlib.util.spec_from_file_location("doe_example_make_responses", ex / "make_responses.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if mod.main([str(ex / "design.json"), str(tmp / "cli" / "design.csv"), str(tmp / "cli" / "responses.csv")]):
        raise RuntimeError("make_responses failed")
    cli.cmd_fit(argparse.Namespace(config=str(ex / "fit.json"), data=str(tmp / "cli" / "responses.csv"),
                                   out=str(tmp / "cli" / "model.json")))
    cli.cmd_optimize(argparse.Namespace(model=str(tmp / "cli" / "model.json"), config=str(ex / "optimize.json"),
                                        out=str(tmp / "cli" / "result.json")))
    design = json.loads((ex / "design.json").read_text(encoding="utf-8"))
    (tmp / "cli" / "designs.json").write_text(json.dumps({"factors": design["factors"], "objective": "rsm",
                                                          "options": DESIGNS_OPTIONS}), encoding="utf-8")
    cli.cmd_designs(argparse.Namespace(config=str(tmp / "cli" / "designs.json"),
                                       out=str(tmp / "cli" / "candidates.json")))
    return {"model": json.loads((tmp / "cli" / "model.json").read_text(encoding="utf-8")),
            "result": json.loads((tmp / "cli" / "result.json").read_text(encoding="utf-8")),
            "designs": json.loads((tmp / "cli" / "candidates.json").read_text(encoding="utf-8"))}


def _gui_workflow(tmp: Path, png: Path) -> dict:
    from PySide6.QtCore import QSettings

    from doe_gui.app import make_app
    from doe_gui.mainwindow import MainWindow
    from doe_gui.pages.analysis_page import AnalysisPage
    from doe_gui.pages.optimize_page import OptimizePage

    make_app()
    settings = QSettings(str(tmp / "settings.ini"), QSettings.IniFormat)
    win = MainWindow(settings=settings, interactive=False)
    if not win.open_example():
        raise RuntimeError(f"example failed: {win.messages}")
    win.go_to(4)
    win.page(AnalysisPage).run_fit()
    if not win.tasks.wait(300):
        raise RuntimeError("fit timed out")
    win.go_to(5)
    win.page(OptimizePage).run_optimize()
    if not win.tasks.wait(300):
        raise RuntimeError("optimisation timed out")
    if win.messages or win.fits is None or win.opt_result is None:
        raise RuntimeError(f"GUI workflow failed: {win.messages}; {win.tasks.last_traceback}")
    win.resize(1400, 900)
    win.grab().save(str(png))
    # report in both formats: proves QTextDocument/QPdfWriter, fonts and the chart backend
    # work in the frozen build (the PDF is kept next to OUT.json for inspection)
    reports = {}
    for suffix in ("pdf", "html"):
        target = png.with_name(f"{png.stem}_rapor.{suffix}")
        if not win.export_report(target) or not win.tasks.wait(300) or win.last_report != target:
            raise RuntimeError(f"report {suffix} failed: {win.messages}; {win.tasks.last_traceback}")
        reports[suffix] = target
    page = win.page(OptimizePage)
    sweet_legend = bool(page.sweet_canvas.figure.axes and page.sweet_canvas.figure.legends)
    path = tmp / "selftest.doeproj"
    win.save_to(path)
    from doe_gui.project import Project

    round_trip = Project.load(path).to_dict() == win.project.to_dict()
    from doe_gui import engine

    designs = engine.candidate_designs(win.project, "rsm", DESIGNS_OPTIONS)
    out = {"fits": {n: fr.to_dict() for n, fr in win.fits.items()}, "result": win.opt_result,
           "round_trip": round_trip, "rows": len(win.project.worksheet), "reports": reports,
           "sweet_spot_drawn": sweet_legend, "designs": designs}
    win.dirty = False
    win.close()
    return out


def _qualitative_check(tmp: Path) -> bool:
    """A 3-level qualitative factor (1.5): the engine (GUI path) and ``cmd_fit`` on the same
    data give the same coefficients, one per non-reference level, and the optimiser picks the
    level with the best mean."""
    import csv

    from doe import cli
    from doe_gui import engine
    from doe_gui.project import Project

    eff = {"Water": 1.0, "EtOH": 6.0, "MeCN": 2.0}
    p = Project()
    p.factors = [{"name": "Solvent", "kind": "categorical", "levels": list(eff)},
                 {"name": "Temp", "kind": "continuous", "low": 20, "high": 60}]
    p.responses = [{"name": "Y"}]
    p.design.update({"type": "full_factorial", "model": "interaction", "center_points": 3, "seed": 1})
    engine.apply_design(p, engine.generate_design(p))
    for i, row in enumerate(p.worksheet):
        row["Y"] = eff[row["Solvent"]] + 0.02 * (float(row["Temp"]) - 40) + 0.01 * (i % 3)
    p.fit["model"] = "interaction"
    p.goals = {"Y": {"goal": "maximize", "low": 0, "target": 8, "weight": 1}}
    p.optimizer["monte_carlo"]["enabled"] = False
    fits = engine.fit_all(p)
    res = engine.run_optimization(p, fits)
    d = tmp / "qual"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "data.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Solvent", "Temp", "Y"])
        for row in p.worksheet:
            w.writerow([row["Solvent"], repr(row["Temp"]), repr(row["Y"])])
    (d / "fit.json").write_text(json.dumps({"factors": p.engine_factors(), "responses": ["Y"],
                                            "model": "interaction"}), encoding="utf-8")
    cli.cmd_fit(argparse.Namespace(config=str(d / "fit.json"), data=str(d / "data.csv"), out=str(d / "m.json")))
    m = json.loads((d / "m.json").read_text(encoding="utf-8"))["responses"]["Y"]
    g = fits["Y"].to_dict()
    return (g["column_names"] == m["column_names"] and "Solvent[MeCN]" in g["column_names"]
            and all(_close(a, b) for a, b in zip(g["coef"], m["coef"]))
            and m["anova"]["regression"]["df"] == 5 and res["x_natural"]["Solvent"] == "EtOH")


def _constrained_check(tmp: Path) -> bool:
    """Linear constraints (1.5): a D-optimal design under A + B <= 10, its fit and optimum
    through the engine (GUI path) and through ``cmd_design``/``cmd_fit``/``cmd_optimize`` agree;
    every run is feasible; the optimum (the unconstrained maximum (9, 9) is outside) lies on the
    boundary."""
    import csv

    from doe import cli
    from doe_gui import engine
    from doe_gui.project import Project

    cons = [{"coefficients": {"A": 1.0, "B": 1.0}, "type": "<=", "rhs": 10.0}]
    factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 10},
               {"name": "B", "kind": "continuous", "low": 0, "high": 10}]
    design = {"type": "d_optimal", "model": "quadratic", "runs": 10, "center_points": 2, "seed": 4, "starts": 4,
              "replicates": 1, "randomize": True}

    def y(a, b):
        return 80 - 5 * ((a - 5) / 5 - 0.8) ** 2 - 4 * ((b - 5) / 5 - 0.8) ** 2

    p = Project()
    p.factors = [dict(f) for f in factors]
    p.responses = [{"name": "Y"}]
    p.constraints = [dict(c) for c in cons]
    p.design.update(design)
    engine.apply_design(p, engine.generate_design(p))
    for i, row in enumerate(p.worksheet):
        row["Y"] = y(row["A"], row["B"]) + 0.01 * (i % 3)
    p.goals = {"Y": {"goal": "maximize", "low": 60, "target": 100, "weight": 1}}
    p.optimizer["monte_carlo"]["enabled"] = False
    fits = engine.fit_all(p)
    res = engine.run_optimization(p, fits)
    d = tmp / "con"
    d.mkdir(parents=True, exist_ok=True)
    (d / "design.json").write_text(json.dumps({"factors": factors, "design": {**design, "constraints": cons}}),
                                   encoding="utf-8")
    cli.cmd_design(argparse.Namespace(config=str(d / "design.json"), out=str(d / "design.csv"), info=None))
    with open(d / "design.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    with open(d / "data.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["A", "B", "Y"])
        for row in p.worksheet:
            w.writerow([repr(row["A"]), repr(row["B"]), repr(row["Y"])])
    (d / "fit.json").write_text(json.dumps({"factors": factors, "responses": ["Y"], "model": "quadratic"}),
                                encoding="utf-8")
    cli.cmd_fit(argparse.Namespace(config=str(d / "fit.json"), data=str(d / "data.csv"), out=str(d / "m.json")))
    (d / "opt.json").write_text(json.dumps({"goals": {"Y": {"goal": "maximize", "low": 60, "target": 100}},
                                            "constraints": cons}), encoding="utf-8")
    cli.cmd_optimize(argparse.Namespace(model=str(d / "m.json"), config=str(d / "opt.json"), out=str(d / "r.json")))
    cr = json.loads((d / "r.json").read_text(encoding="utf-8"))
    same_design = len(rows) == len(p.worksheet) and all(
        float(c["A"]) == g["A"] and float(c["B"]) == g["B"] for c, g in zip(rows, p.worksheet))
    feasible = all(g["A"] + g["B"] <= 10 + 1e-9 for g in p.worksheet)
    lhs = res["x_natural"]["A"] + res["x_natural"]["B"]
    return (same_design and feasible and abs(lhs - 10) < 1e-3 and lhs <= 10 + 1e-9
            and all(_close(res["x_natural"][k], cr["x_natural"][k]) for k in ("A", "B"))
            and _close(res["desirability"], cr["desirability"])
            and _close(res["constraints"][0]["value"], cr["constraints"][0]["value"]))


def run_selftest(out_path: str) -> int:
    from doe_gui import __version__
    from doe_gui.resources import base_dir, is_frozen

    out = Path(out_path).resolve()
    report: dict = {"app_version": __version__, "frozen": is_frozen(), "base_dir": str(base_dir()),
                    "python": sys.version.split()[0], "checks": {}, "errors": []}
    t0 = time.monotonic()
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="doe-selftest-") as tmpdir:
            tmp = Path(tmpdir)
            png = out.with_suffix(".png")
            gui = _gui_workflow(tmp, png)
            cli = _cli_workflow(tmp)
        c = report["checks"]
        c["gui_rows"] = gui["rows"] == 17
        c["project_round_trip"] = gui["round_trip"]
        c["screenshot"] = png.is_file() and png.stat().st_size > 10_000
        for name, g in gui["fits"].items():
            m = cli["model"]["responses"][name]
            c[f"coef_equal_{name}"] = (g["term_names"] == m["term_names"]
                                       and all(_close(a, b) for a, b in zip(g["coef"], m["coef"])))
            c[f"q2_equal_{name}"] = _close(g["summary"]["Q2"], m["summary"]["Q2"])
        c["sweet_spot_drawn"] = gui["sweet_spot_drawn"]
        with tempfile.TemporaryDirectory(prefix="doe-selftest-q-") as qdir:
            c["qualitative_3_levels"] = _qualitative_check(Path(qdir))
            c["constraints"] = _constrained_check(Path(qdir))
        c["designs_equal"] = (gui["designs"] == cli["designs"] and gui["designs"]["recommended"] == "ccf"
                              and gui["designs"]["candidates"][0]["df"]["lack_of_fit"] == 5)
        pdf = gui["reports"]["pdf"].read_bytes()
        c["report_pdf"] = (pdf.startswith(b"%PDF") and len(pdf) > 50_000 and b"/FontFile" in pdf
                           and pdf.count(b"/Subtype /Image") >= 5)
        html = gui["reports"]["html"].read_text(encoding="utf-8")
        from doe_gui.pages.base import fmt

        c["report_html_numbers"] = (all(f">{fmt(g['summary'][k])}<" in html for g in gui["fits"].values()
                                        for k in ("R2", "Q2"))
                                    and f"{gui['result']['desirability']:.2f}" in html
                                    and html.count("data:image/png;base64,") >= 5)
        report["report_pdf"] = str(gui["reports"]["pdf"])
        r, cr = gui["result"], cli["result"]
        c["optimum_equal"] = all(_close(r["x_natural"][k], v) for k, v in cr["x_natural"].items())
        c["desirability_equal"] = _close(r["desirability"], cr["desirability"])
        c["pof_equal"] = (r["monte_carlo"]["probability_of_failure"]
                          == cr["monte_carlo"]["probability_of_failure"])
        report["fit"] = {n: {k: g["summary"][k] for k in ("R2", "Q2", "model_validity", "reproducibility")}
                         for n, g in gui["fits"].items()}
        report["optimum"] = {"x_natural": r["x_natural"], "predicted": r["predicted"],
                             "desirability": r["desirability"],
                             "probability_of_failure": r["monte_carlo"]["probability_of_failure"]}
        report["screenshot"] = str(png)
    except Exception:  # noqa: BLE001 - the report is the result
        report["errors"].append(traceback.format_exc())
    report["seconds"] = round(time.monotonic() - t0, 2)
    report["ok"] = not report["errors"] and bool(report["checks"]) and all(report["checks"].values())
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    return 0 if report["ok"] else 1
