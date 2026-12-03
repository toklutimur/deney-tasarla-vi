import csv
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from doe.cli import main

ROOT = Path(__file__).resolve().parents[1]
FACTORS = [{"name": "A", "low": 0, "high": 10}, {"name": "B", "low": -5, "high": 5},
           {"name": "C", "low": 1, "high": 2}]


def _write(path: Path, obj) -> str:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return str(path)


def _rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def test_example_end_to_end_subprocess(tmp_path):
    proc = subprocess.run([sys.executable, str(ROOT / "examples" / "run_example.py"), str(tmp_path)],
                          capture_output=True, text=True, cwd=ROOT)
    assert proc.returncode == 0, proc.stderr
    design = _rows(tmp_path / "design.csv")
    assert len(design) == 8 + 6 + 3  # CCF, 3 factors, 3 centre points
    assert sorted(int(r["run_order"]) for r in design) == list(range(1, 18))
    model = json.loads((tmp_path / "model.json").read_text())
    y = model["responses"]["Yield"]
    assert y["summary"]["R2"] > 0.98 and y["summary"]["Q2"] > 0.95
    coef = dict(zip(y["term_names"], y["coef"]))
    assert coef["Temperature"] == pytest.approx(5.0, abs=0.5)   # true process: +5A
    assert coef["Temperature^2"] == pytest.approx(-4.0, abs=1.0)
    assert "refinement" in y
    res = json.loads((tmp_path / "result.json").read_text())
    assert 40 <= res["x_natural"]["Temperature"] <= 80
    assert res["predicted"]["Impurity"] < 2.0
    assert 0.0 <= res["monte_carlo"]["probability_of_failure"] <= 1.0
    assert res["monte_carlo"]["n"] == 10000 and res["monte_carlo"]["seed"] == 1
    assert len(res["starts"]) >= 2


@pytest.mark.parametrize("request_, runs", [
    ({"type": "full_factorial", "center_points": 0}, 8),
    ({"type": "fractional_factorial", "p": 1, "center_points": 2}, 6),
    ({"type": "plackett_burman"}, 8),
    ({"type": "box_behnken"}, 15),
    ({"type": "ccd", "variant": "cci", "replicates": 2}, 34),
    ({"type": "d_optimal", "runs": 12, "seed": 1}, 12),
    ({"type": "i_optimal", "runs": 12, "seed": 1, "starts": 3}, 12),
])
def test_design_cli_all_types(tmp_path, request_, runs, capsys):
    cfg = _write(tmp_path / "d.json", {"factors": FACTORS, "design": request_})
    rc = main(["design", "--config", cfg, "--out", str(tmp_path / "d.csv"), "--info", str(tmp_path / "i.json")])
    assert rc == 0
    rows = _rows(tmp_path / "d.csv")
    assert len(rows) == runs
    for r in rows:
        assert 0 - 1e-9 <= float(r["A"]) <= 10 + 1e-9 or request_["type"] == "ccd"
    info = json.loads((tmp_path / "i.json").read_text())
    assert info["diagnostics"]["n_runs"] == runs
    if request_["type"] == "fractional_factorial":
        assert info["design"]["resolution"] == 3


def test_fit_cli_pls_and_optimize_derringer(tmp_path, capsys):
    rng = np.random.default_rng(0)
    rows = []
    for a in (0, 5, 10):
        for b in (-5, 0, 5):
            for c in (1, 2):
                ca, cb = (a - 5) / 5, b / 5
                rows.append({"A": a, "B": b, "C": c, "Y": 10 + 2 * ca - cb + rng.normal(0, 0.01), "Z": ""})
    with open(tmp_path / "data.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["A", "B", "C", "Y", "Z"])
        w.writeheader()
        w.writerows(rows)
    fit_cfg = _write(tmp_path / "fit.json", {"factors": FACTORS, "responses": ["Y"], "model": "linear",
                                             "method": "pls", "cv": "kfold"})
    assert main(["fit", "--config", fit_cfg, "--data", str(tmp_path / "data.csv"),
                 "--out", str(tmp_path / "m.json")]) == 0
    m = json.loads((tmp_path / "m.json").read_text())["responses"]["Y"]
    assert m["method"] == "pls" and m["n_components"] >= 1
    assert dict(zip(m["term_names"], m["coef"]))["A"] == pytest.approx(2.0, abs=0.05)
    opt_cfg = _write(tmp_path / "o.json", {"scheme": "derringer", "fixed": {"C": 1.5},
                                           "goals": {"Y": {"goal": "maximize", "low": 5, "target": 20}}})
    assert main(["optimize", "--model", str(tmp_path / "m.json"), "--config", opt_cfg,
                 "--out", str(tmp_path / "r.json")]) == 0
    r = json.loads((tmp_path / "r.json").read_text())
    assert r["x_natural"]["A"] == pytest.approx(10.0, abs=1e-6)  # +A, -B: corner A high, B low
    assert r["x_natural"]["B"] == pytest.approx(-5.0, abs=1e-6)
    assert r["x_natural"]["C"] == pytest.approx(1.5)


def test_cli_errors_exit_2(tmp_path, capsys):
    bad = _write(tmp_path / "bad.json", {"factors": FACTORS, "design": {"type": "nope"}})
    assert main(["design", "--config", bad, "--out", str(tmp_path / "x.csv")]) == 2
    assert "unknown design type" in capsys.readouterr().err
    assert main(["design", "--config", str(tmp_path / "missing.json"), "--out", "x.csv"]) == 2
    proc = subprocess.run([sys.executable, "-m", "doe", "--help"], capture_output=True, text=True, cwd=ROOT)
    assert proc.returncode == 0 and "optimize" in proc.stdout


CAT_FACTORS = [{"name": "T", "low": 20, "high": 80},
               {"name": "Cat", "kind": "categorical", "levels": ["a", "b"]}]


def test_categorical_full_factorial_centre_points(tmp_path, capsys):
    cfg = _write(tmp_path / "d.json", {"factors": CAT_FACTORS, "design": {"type": "full_factorial"}})
    assert main(["design", "--config", cfg, "--out", str(tmp_path / "d.csv")]) == 0
    rows = _rows(tmp_path / "d.csv")
    assert len(rows) == 4 + 3
    assert {r["Cat"] for r in rows} == {"a", "b"}
    centre = [r for r in rows if r["run_type"] == "centre"]
    assert all(float(r["T"]) == 50.0 for r in centre)
    assert sorted(r["Cat"] for r in centre) == ["a", "a", "b"]  # alternates across levels


def test_categorical_d_optimal_quadratic_and_rsm_rejected(tmp_path, capsys):
    cfg = _write(tmp_path / "d.json", {"factors": CAT_FACTORS,
                                       "design": {"type": "d_optimal", "runs": 8, "seed": 1}})
    assert main(["design", "--config", cfg, "--out", str(tmp_path / "d.csv"),
                 "--info", str(tmp_path / "i.json")]) == 0
    rows = _rows(tmp_path / "d.csv")
    assert {r["Cat"] for r in rows} == {"a", "b"}
    info = json.loads((tmp_path / "i.json").read_text())
    assert info["diagnostics"]["n_terms"] == 5  # no Cat^2
    assert info["design"]["n_candidates"] == 3 * 2  # Cat only at its two levels
    bad = _write(tmp_path / "c.json", {"factors": CAT_FACTORS, "design": {"type": "ccd"}})
    assert main(["design", "--config", bad, "--out", str(tmp_path / "x.csv")]) == 2
    assert "continuous factors" in capsys.readouterr().err


def test_categorical_fit_optimize_mc_chain(tmp_path, capsys):
    rows = [{"T": t, "Cat": c, "Y": 10 + 0.5 * (t - 50) / 30 + (4 if c == "b" else -4)}
            for t in (20, 50, 80) for c in ("a", "b") for _ in range(2)]
    with open(tmp_path / "data.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["T", "Cat", "Y"])
        w.writeheader()
        w.writerows(rows)
    fit_cfg = _write(tmp_path / "f.json", {"factors": CAT_FACTORS, "responses": ["Y"], "model": "quadratic"})
    assert main(["fit", "--config", fit_cfg, "--data", str(tmp_path / "data.csv"),
                 "--out", str(tmp_path / "m.json")]) == 0
    m = json.loads((tmp_path / "m.json").read_text())["responses"]["Y"]
    assert "Cat^2" not in m["term_names"]
    # Target 10 is met exactly at the (impossible) continuous Cat = 0; a level must be chosen.
    opt = _write(tmp_path / "o.json", {"goals": {"Y": {"goal": "target", "low": 0, "target": 10, "high": 20}},
                                       "monte_carlo": {"n": 200, "seed": 3,
                                                       "distributions": {"T": {"type": "normal", "sd": 1}}}})
    assert main(["optimize", "--model", str(tmp_path / "m.json"), "--config", opt,
                 "--out", str(tmp_path / "r.json")]) == 0
    r = json.loads((tmp_path / "r.json").read_text())
    assert r["x_natural"]["Cat"] in ("a", "b")
    assert r["x_coded"][1] in (-1.0, 1.0)
    assert {s["x"][1] for s in r["starts"]} == {-1.0, 1.0}  # both levels searched
    assert r["monte_carlo"]["probability_of_failure"] == 0.0


def test_cli_residual_noise_flag(tmp_path, capsys):
    rng = np.random.default_rng(1)
    rows = [{"A": a, "B": b, "C": 1.5, "Y": 10 + 2 * (a - 5) / 5 + rng.normal(0, 0.5)}
            for a in (0, 5, 10) for b in (-5, 0, 5) for _ in range(2)]
    with open(tmp_path / "data.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["A", "B", "C", "Y"])
        w.writeheader()
        w.writerows(rows)
    fit_cfg = _write(tmp_path / "f.json", {"factors": FACTORS, "responses": ["Y"], "model": ["A"]})
    assert main(["fit", "--config", fit_cfg, "--data", str(tmp_path / "data.csv"),
                 "--out", str(tmp_path / "m.json")]) == 0
    probs = {}
    for flag in (False, True):
        opt = _write(tmp_path / "o.json", {"goals": {"Y": {"goal": "target", "low": 9.5, "target": 10, "high": 10.5}},
                                           "monte_carlo": {"n": 2000, "seed": 1, "residual_noise": flag}})
        assert main(["optimize", "--model", str(tmp_path / "m.json"), "--config", opt,
                     "--out", str(tmp_path / "r.json")]) == 0
        mc = json.loads((tmp_path / "r.json").read_text())["monte_carlo"]
        assert mc["residual_noise"] is flag
        probs[flag] = mc["probability_of_failure"]
    assert probs[False] == 0.0  # set point predicts the target exactly, no spread
    assert probs[True] > 0.03   # residual t noise pushes runs outside the +-0.5 window


def test_cli_creates_missing_output_directories(tmp_path, capsys):
    """--out/--info under directories that do not exist yet are created, for every command."""
    cfg = _write(tmp_path / "d.json", {"factors": FACTORS, "design": {"type": "full_factorial", "seed": 1}})
    out = tmp_path / "new" / "deeper" / "d.csv"
    info = tmp_path / "other" / "x" / "i.json"
    assert main(["design", "--config", cfg, "--out", str(out), "--info", str(info)]) == 0
    assert out.is_file() and info.is_file()
    rows = _rows(out)
    with open(tmp_path / "data.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["A", "B", "C", "Y"])
        w.writeheader()
        for r in rows:
            w.writerow({"A": r["A"], "B": r["B"], "C": r["C"], "Y": float(r["A"]) + float(r["B"])})
    fit_cfg = _write(tmp_path / "f.json", {"factors": FACTORS, "responses": ["Y"], "model": "linear"})
    model = tmp_path / "m" / "n" / "model.json"
    assert main(["fit", "--config", fit_cfg, "--data", str(tmp_path / "data.csv"), "--out", str(model)]) == 0
    assert model.is_file()
    opt = _write(tmp_path / "o.json", {"goals": {"Y": {"goal": "maximize", "low": 0, "target": 15}}})
    res = tmp_path / "r" / "s" / "result.json"
    assert main(["optimize", "--model", str(model), "--config", opt, "--out", str(res)]) == 0
    assert json.loads(res.read_text())["x_natural"]["A"] == pytest.approx(10.0, abs=1e-3)
