"""Input checking and size caps (QA cycle 1, defects 6, 7, 8).

Every malformed config exits with code 2 and one ``error:`` line (no traceback); oversized
requests are refused before anything is allocated; the GUI spin boxes use the engine caps;
many factors give a clear message and the design comparison offers no absurd run counts."""

import json
import math
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from doe import limits  # noqa: E402
from doe.cli import main  # noqa: E402
from doe.design import DesignError, build_design, planned_runs  # noqa: E402
from doe.design.select import candidate_designs  # noqa: E402
from doe.factors import FactorSet  # noqa: E402

F2 = [{"name": "A", "low": 0, "high": 10}, {"name": "B", "low": 0, "high": 10}]


def run(tmp_path, capsys, cmd, cfg, **files):
    c = tmp_path / "c.json"
    c.write_text(cfg if isinstance(cfg, str) else json.dumps(cfg), encoding="utf-8")
    args = [cmd, "--config", str(c), "--out", str(tmp_path / "o.out")]
    for k, v in files.items():
        p = tmp_path / f"{k}.in"
        p.write_text(v if isinstance(v, str) else json.dumps(v), encoding="utf-8")
        args += [f"--{k}", str(p)]
    capsys.readouterr()
    rc = main(args)
    err = capsys.readouterr().err
    return rc, err


DESIGN_BAD = {
    "config is a list": [1, 2],
    "config is a text": "\"x\"",
    "factors is a number": {"factors": 5},
    "factors is a text": {"factors": "AB"},
    "factor is a text": {"factors": ["A"]},
    "low is null": {"factors": [{"name": "A", "low": None, "high": 1}]},
    "low is a list": {"factors": [{"name": "A", "low": [1], "high": 2}]},
    "design is a list": {"factors": F2, "design": [1]},
    "model is a number": {"factors": F2, "design": {"type": "d_optimal", "model": 5, "runs": 10}},
    "seed is text": {"factors": F2, "design": {"type": "ccd", "seed": "x"}},
    "center_points is non-numeric text": {"factors": F2, "design": {"type": "ccd", "center_points": "three"}},
    "center_points 1e9": {"factors": F2, "design": {"type": "ccd", "center_points": 10 ** 9}},
    "replicates 1e8": {"factors": F2, "design": {"type": "full_factorial", "replicates": 10 ** 8}},
    "levels 1e5": {"factors": F2, "design": {"type": "full_factorial", "levels": 100000}},
    "d-optimal runs 1e7": {"factors": F2, "design": {"type": "d_optimal", "runs": 10 ** 7}},
    "d-optimal starts 1e9": {"factors": F2, "design": {"type": "d_optimal", "runs": 8, "starts": 10 ** 9}},
    "40-factor full factorial": {"factors": [{"name": f"X{i}", "low": 0, "high": 1} for i in range(40)],
                                 "design": {"type": "full_factorial"}},
    "33-factor CCD": {"factors": [{"name": f"X{i}", "low": 0, "high": 1} for i in range(33)],
                      "design": {"type": "ccd"}},
}


@pytest.mark.parametrize("label", sorted(DESIGN_BAD))
def test_design_rejects_malformed_or_oversized_config(tmp_path, capsys, label):
    rc, err = run(tmp_path, capsys, "design", DESIGN_BAD[label])
    assert rc == 2 and err.startswith("error: ") and "Traceback" not in err, err
    assert len(err.strip().splitlines()) == 1


def test_designs_rejects_bad_options(tmp_path, capsys):
    for opts, word in (([1], "object"), ({"center_points": 10 ** 9}, "largest allowed"),
                       ({"starts": "x"}, "whole number")):
        rc, err = run(tmp_path, capsys, "designs", {"factors": F2, "objective": "rsm", "options": opts})
        assert rc == 2 and word in err, err


CSV = "A,B,Y\n0,0,1\n10,0,2\n0,10,3\n10,10,4\n5,5,2.5\n5,5,2.6\n0,5,2\n10,5,3\n5,0,1.5\n5,10,3.5\n"


@pytest.mark.parametrize("cfg", [
    {"factors": F2, "responses": 5, "model": "linear"},
    {"factors": F2, "responses": "Y", "model": "linear"},
    {"factors": F2, "responses": ["Y"], "model": 3},
    {"factors": F2, "responses": ["Y"], "model": ["A", 5]},
    {"factors": F2, "responses": ["Y"], "model": "linear", "method": "pls", "n_components": "x"},
    {"factors": F2, "responses": ["Y"], "model": "linear", "refine": True, "refine_tolerance": "x"},
    # QA3: an integer beyond float range (JSON allows it) made float() overflow: exit 3
    {"factors": F2, "responses": ["Y"], "model": "linear", "refine": True, "refine_tolerance": 10 ** 400},
])
def test_fit_rejects_malformed_config(tmp_path, capsys, cfg):
    rc, err = run(tmp_path, capsys, "fit", cfg, data=CSV)
    assert rc == 2 and err.startswith("error: ") and "Traceback" not in err, err


@pytest.fixture
def model_file(tmp_path, capsys):
    rc, _ = run(tmp_path, capsys, "fit", {"factors": F2, "responses": ["Y"], "model": "linear"}, data=CSV)
    assert rc == 0
    return json.loads((tmp_path / "o.out").read_text(encoding="utf-8"))


GOAL = {"Y": {"goal": "maximize", "low": 1, "target": 4}}


@pytest.mark.parametrize("cfg", [
    {"goals": [1]},
    {"goals": {"Y": {"goal": "maximize", "low": 1, "target": 4, "weight": "x"}}},
    {"goals": GOAL, "monte_carlo": True},
    {"goals": GOAL, "monte_carlo": [1]},
    {"goals": GOAL, "monte_carlo": {"n": 10 ** 10}},
    {"goals": GOAL, "monte_carlo": {"n": 100, "seed": "x"}},
    {"goals": GOAL, "lower": [1]},
    {"goals": GOAL, "fixed": {"A": None}},
    {"goals": {"Y": {"goal": "maximize", "low": 1, "target": 4, "weight": 10 ** 400}}},
])
def test_optimize_rejects_malformed_config(tmp_path, capsys, model_file, cfg):
    rc, err = run(tmp_path, capsys, "optimize", cfg, model=model_file)
    assert rc == 2 and err.startswith("error: ") and "Traceback" not in err, err


@pytest.mark.parametrize("change", ["term", "responses", "summary", "coef"])
def test_optimize_rejects_a_malformed_model_file(tmp_path, capsys, model_file, change):
    m = model_file
    if change == "term":
        m["responses"]["Y"]["terms"] = ["Z"]
    elif change == "responses":
        m["responses"] = []
    elif change == "summary":
        m["responses"]["Y"]["summary"] = None
    else:
        m["responses"]["Y"]["coef"] = m["responses"]["Y"]["coef"][:-1]
    rc, err = run(tmp_path, capsys, "optimize", {"goals": GOAL}, model=m)
    assert rc == 2 and err.startswith("error: ") and "Traceback" not in err, err


def test_internal_error_is_one_line_exit_3(tmp_path, capsys, monkeypatch):
    """The last-resort handler: a bug the checks miss is not reported as an input error."""
    import doe.cli as cli

    def boom(args):
        raise RuntimeError("simulated bug")

    parser = cli.build_parser()
    monkeypatch.setattr(cli, "build_parser", lambda: parser)
    parser._subparsers._group_actions[0].choices["design"].set_defaults(func=boom)
    monkeypatch.delenv("DOE_TRACEBACK", raising=False)
    rc, err = run(tmp_path, capsys, "design", {"factors": F2})
    assert rc == 3 and err.startswith("error: internal error (RuntimeError: simulated bug)")


def test_planned_runs_match_built_designs():
    fs = FactorSet.from_dicts(F2 + [{"name": "C", "low": 0, "high": 1}])
    for req in ({"type": "full_factorial", "levels": 3, "center_points": 2, "replicates": 2},
                {"type": "fractional_factorial", "p": 1, "foldover": True},
                {"type": "ccd", "center_points": 4}, {"type": "box_behnken"},
                {"type": "d_optimal", "runs": 12, "center_points": 1}):
        design, _ = build_design(fs, req)
        assert planned_runs(fs, req) == design.n_runs, req


def test_run_cap_is_checked_before_building():
    fs = FactorSet.from_dicts([{"name": f"X{i}", "low": 0, "high": 1} for i in range(14)])
    assert planned_runs(fs, {"type": "full_factorial"}) == 2 ** 14 + 3 > limits.MAX_RUNS
    with pytest.raises(DesignError, match="more than the largest allowed"):
        build_design(fs, {"type": "full_factorial"})
    with pytest.raises(DesignError, match="candidate set has 4782969 points"):
        build_design(fs, {"type": "d_optimal", "runs": 200})


def test_many_factors_give_reasons_not_numpy_errors():
    """33 quantitative factors (numpy builds at most 32-dimensional grids): every RSM candidate is
    skipped with a reason; 12 factors: no 4123-run CCF is offered."""
    fs = FactorSet.from_dicts([{"name": f"X{i}", "low": 0, "high": 1} for i in range(33)])
    res = candidate_designs(fs, "rsm")
    assert res["candidates"] == [] and {s["key"] for s in res["skipped"]} == {"ccf", "ccc", "bbd", "d_optimal"}
    assert all(s["reason"] for s in res["skipped"])
    from doe_gui.texts import candidate_reason

    assert {candidate_reason(s["reason"]) for s in res["skipped"]} == {"deney sayısı çok büyük",
                                                                     "aday nokta sayısı çok büyük"}
    fs12 = FactorSet.from_dicts([{"name": f"X{i}", "low": 0, "high": 1} for i in range(12)])
    res = candidate_designs(fs12, "rsm")
    assert all(c["total_runs"] <= limits.MAX_OFFERED_RUNS for c in res["candidates"])
    ccf = next(s for s in res["skipped"] if s["key"] == "ccf")
    assert ccf["reason"].startswith(f"{2 ** 12 + 24 + 3} runs is more than")
    assert [c["key"] for c in res["candidates"]] == ["bbd"]


def test_candidate_count_has_no_integer_overflow():
    """3^40 overflows int64 (np.prod gave a negative count that passed the size check)."""
    fs = FactorSet.from_dicts([{"name": f"X{i}", "low": 0, "high": 1} for i in range(40)])
    res = candidate_designs(fs, "rsm", {"model": "quadratic"})
    reason = next(s["reason"] for s in res["skipped"] if s["key"] == "d_optimal")
    assert str(3 ** 40) in reason and math.prod([3] * 40) > 2 ** 63


def test_turkish_messages_for_caps():
    from doe_gui.texts import error_message

    fs = FactorSet.from_dicts(F2)
    with pytest.raises(DesignError) as e:
        build_design(fs, {"type": "ccd", "center_points": 50})
    msg = error_message(e.value)
    assert msg.startswith("Bir ayar izin verilen en büyük değeri aşıyor")


def test_gui_spin_boxes_use_the_engine_caps(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings

    from gui_support import dispose
    from doe_gui.app import make_app
    from doe_gui.mainwindow import MainWindow
    from doe_gui.pages.optimize_page import OptimizePage

    make_app()
    win = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    try:
        wiz = win.new_design()
        assert wiz.center_spin.maximum() == limits.MAX_CENTER_POINTS
        assert wiz.rep_spin.maximum() == limits.MAX_REPLICATES
        assert wiz.max_runs.maximum() == limits.MAX_RUNS
        wiz.close()
        assert win.open_example()
        assert win.page(OptimizePage).mc_n.maximum() == limits.MAX_MC_N
    finally:
        dispose(win)
