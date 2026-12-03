"""Numbers written as text in CLI configs (QA cycle 2, defect D10).

1.5.0 accepted ``"cv_groups": "5"``, ``"low": "70"``, ``"n": "1000"`` and ``"fixed": {"C": "2"}``
(it converted them with int()/float()); the QA cycle 1 type checks rejected them while factor
low/high text was still accepted. Our choice (``doe.limits``): a text holding a plain decimal
number is accepted everywhere a config number is read, and gives exactly the same output as the
number; a count must be integral; bools, non-numeric and non-finite texts exit 2."""

import copy
import json
from pathlib import Path

import pytest

from doe import limits
from doe.cli import main

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
F3 = json.loads((EX / "design.json").read_text())["factors"]
CSV_HEAD = "Temperature,Time,Catalyst,Yield,Impurity\n"
CSV = CSV_HEAD + "".join(f"{t},{s},{c},{70 + (i % 5) + 0.3 * i},{1 + 0.1 * (i % 3)}\n" for i, (t, s, c) in enumerate(
    [(40, 10, 1), (80, 10, 1), (40, 50, 1), (80, 50, 1), (40, 10, 3), (80, 10, 3), (40, 50, 3), (80, 50, 3),
     (40, 30, 2), (80, 30, 2), (60, 10, 2), (60, 50, 2), (60, 30, 1), (60, 30, 3), (60, 30, 2), (60, 30, 2),
     (60, 30, 2)]))


def _run(tmp_path, cmd, cfg, **files) -> tuple[int, str | None]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    c = tmp_path / "c.json"
    c.write_text(json.dumps(cfg), encoding="utf-8")
    out = tmp_path / "o.out"
    if out.exists():
        out.unlink()
    args = [cmd, "--config", str(c), "--out", str(out)]
    for k, v in files.items():
        p = tmp_path / f"{k}.in"
        p.write_text(v, encoding="utf-8")
        args += [f"--{k}", str(p)]
    rc = main(args)
    return rc, out.read_text(encoding="utf-8") if rc == 0 else None


def _set(cfg, path, value):
    c = copy.deepcopy(cfg)
    d = c
    for k in path[:-1]:
        d = d[k]
    d[path[-1]] = value
    return c


FIT = json.loads((EX / "fit.json").read_text())
OPT = json.loads((EX / "optimize.json").read_text())
DOPT = {"factors": F3, "design": {"type": "d_optimal", "model": "quadratic", "runs": 14, "center_points": 2,
                                  "seed": 3, "starts": 2, "levels": 3, "max_iter": 50}}
SEL = {"factors": F3, "objective": "rsm", "options": {"center_points": 3, "replicates": 1, "max_runs": 40,
                                                       "min_df": 1, "min_power": 0.1, "starts": 2, "seed": 1}}


@pytest.fixture(scope="module")
def model_json(tmp_path_factory):
    d = tmp_path_factory.mktemp("m")
    rc, out = _run(d, "fit", FIT, data=CSV)
    assert rc == 0
    return out


@pytest.mark.parametrize("path,text", [
    (["design", "runs"], "14"), (["design", "center_points"], "2"), (["design", "seed"], "3"),
    (["design", "starts"], "2"), (["design", "levels"], "3"), (["design", "max_iter"], "50.0"),
])
def test_design_numeric_text_equals_number(tmp_path, path, text):
    base = _run(tmp_path / "a", "design", DOPT)
    alt = _run(tmp_path / "b", "design", _set(DOPT, path, text))
    assert base[0] == 0 and alt == base


@pytest.mark.parametrize("key,text", [("center_points", "3"), ("max_runs", "40"), ("min_df", " 1 "),
                                      ("min_power", "0.1"), ("starts", "2"), ("seed", "1")])
def test_designs_numeric_text_equals_number(tmp_path, key, text):
    base = _run(tmp_path / "a", "designs", SEL)
    assert base[0] == 0 and _run(tmp_path / "b", "designs", _set(SEL, ["options", key], text)) == base


@pytest.mark.parametrize("key,text", [("cv_groups", "7"), ("refine_tolerance", "0")])
def test_fit_numeric_text_equals_number(tmp_path, key, text):
    base = _run(tmp_path / "a", "fit", FIT, data=CSV)
    assert base[0] == 0 and _run(tmp_path / "b", "fit", _set(FIT, [key], text), data=CSV) == base


@pytest.mark.parametrize("path,text", [
    (["goals", "Yield", "low"], "70"), (["goals", "Yield", "target"], "90"), (["goals", "Yield", "weight"], "1"),
    (["monte_carlo", "n"], "10000"), (["monte_carlo", "seed"], "1"),
])
def test_optimize_numeric_text_equals_number(tmp_path, model_json, path, text):
    base = _run(tmp_path / "a", "optimize", OPT, model=model_json)
    assert base[0] == 0 and _run(tmp_path / "b", "optimize", _set(OPT, path, text), model=model_json) == base


def test_optimize_fixed_and_bounds_as_text(tmp_path, model_json):
    cfg = dict(OPT, fixed={"Catalyst": 2}, lower={"Time": 20})
    base = _run(tmp_path / "a", "optimize", cfg, model=model_json)
    alt = _run(tmp_path / "b", "optimize", dict(OPT, fixed={"Catalyst": "2"}, lower={"Time": "20"}), model=model_json)
    assert base[0] == 0 and alt == base
    assert json.loads(base[1])["x_natural"]["Catalyst"] == pytest.approx(2.0)


@pytest.mark.parametrize("bad", ["abc", "nan", "inf", "-inf", "1_0", "0x10", "1.5", True, "", "٣"])
def test_count_rejects_non_numeric_non_integral_and_bool(tmp_path, capsys, bad):
    rc, _ = _run(tmp_path, "fit", _set(FIT, ["cv_groups"], bad), data=CSV)
    assert rc == 2 and "cv_groups must be a whole number" in capsys.readouterr().err


@pytest.mark.parametrize("bad", ["abc", "nan", "inf", True, "1e999"])
def test_goal_and_factor_limit_reject_bad_text(tmp_path, capsys, model_json, bad):
    assert _run(tmp_path / "o", "optimize", _set(OPT, ["goals", "Yield", "low"], bad), model=model_json)[0] == 2
    assert _run(tmp_path / "d", "design", {"factors": _set(F3, [0, "low"], bad),
                                           "design": {"type": "full_factorial"}})[0] == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err and err.count("error: ") == 2


def test_check_functions_convert():
    assert limits.check_int("12", "x") == 12 and isinstance(limits.check_int("12.0", "x"), int)
    assert limits.check_number(" -1.5e1 ", "x") == -15.0
    assert limits.check_seed("7", "s") == 7
    with pytest.raises(limits.LimitError):
        limits.check_number("1e999", "x")   # overflows to inf
    with pytest.raises(limits.LimitError):
        limits.check_int("2.5", "x")
