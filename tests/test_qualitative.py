"""Qualitative (categorical) factors with more than 2 levels: coding, designs, fit, optimiser,
Monte Carlo and the CLI, checked against closed-form results (cell means, one-way ANOVA)."""

from __future__ import annotations

import csv
import json
from itertools import product

import numpy as np
import pytest
from scipy import stats

from doe.cli import _clean, main
from doe.design import DesignError, build_design
from doe.design.diagnostics import coefficient_power, design_diagnostics
from doe.design.select import candidate_designs
from doe.factors import MAX_LEVELS, Factor, FactorError, FactorSet, level_codes
from doe.fit import backward_eliminate, fit_response
from doe.fit.model import ResponseModel
from doe.optimize import Goal, optimize, probability_of_failure
from doe.terms import (TermError, column_names, column_terms, contrast, expand_model, model_matrix,
                       n_columns)

SOLVENT = {"name": "Solvent", "kind": "categorical", "levels": ["Water", "EtOH", "MeCN"]}
TEMP = {"name": "Temp", "low": 20, "high": 60}


def fs3(*extra) -> FactorSet:
    return FactorSet.from_dicts([SOLVENT, *extra])


# --- coding ---------------------------------------------------------------------------

@pytest.mark.parametrize("k", [2, 3, 4, 7])
def test_contrast_columns_sum_to_zero_over_levels(k):
    C = contrast(level_codes(k), k)
    assert C.shape == (k, k - 1)
    assert np.allclose(C.sum(axis=0), 0.0)               # sum-to-zero identity
    assert np.allclose(C[0], -1.0)                       # reference = first level
    assert np.allclose(C[1:], np.eye(k - 1))             # +1 at its own level, 0 elsewhere
    assert np.linalg.matrix_rank(np.column_stack([np.ones(k), C])) == k


def test_two_level_coding_unchanged():
    # a 2-level factor is the -1/+1 column of v1, with or without the levels dict
    f = FactorSet.from_dicts([{"name": "S", "kind": "categorical", "levels": ["a", "b"]}, TEMP])
    coded = f.to_coded([["a", 20], ["b", 60], ["a", 40]])
    assert coded[:, 0].tolist() == [-1.0, 1.0, -1.0]
    terms = expand_model("quadratic", 2, f.names, f.qual)
    assert np.array_equal(model_matrix(coded, terms, f.qual), model_matrix(coded, terms))
    assert column_names(terms, f.names, f.qual) == ["1", "S", "Temp", "S*Temp", "Temp^2"]


def test_position_codes_roundtrip_and_validation():
    f = fs3()
    coded = f.to_coded([["Water"], ["EtOH"], ["MeCN"]])
    assert coded[:, 0].tolist() == [-1.0, 0.0, 1.0]
    assert [r[0] for r in f.to_natural(coded)] == ["Water", "EtOH", "MeCN"]
    with pytest.raises(FactorError):
        f.to_coded([["Acetone"]])
    with pytest.raises(FactorError):
        f.to_natural(np.array([[0.5]]))
    with pytest.raises(FactorError):
        Factor("S", kind="categorical", levels=("a", "a", "b"))
    with pytest.raises(FactorError):
        FactorSet.from_dicts([{"name": "S", "kind": "categorical", "levels": [str(i) for i in range(MAX_LEVELS + 1)]}])
    with pytest.raises(TermError):
        model_matrix(np.array([[0.5]]), [(), (0,)], f.qual)   # not a level code


def test_interaction_expansion_columns_and_labels():
    f = FactorSet.from_dicts([SOLVENT, TEMP, {"name": "Cat", "kind": "categorical", "levels": ["p", "q"]}])
    terms = expand_model("interaction", 3, f.names, f.qual)
    names = column_names(terms, f.names, f.qual)
    assert names == ["1", "Solvent[EtOH]", "Solvent[MeCN]", "Temp", "Cat",
                     "Solvent[EtOH]*Temp", "Solvent[MeCN]*Temp", "Solvent[EtOH]*Cat", "Solvent[MeCN]*Cat",
                     "Temp*Cat"]
    assert n_columns(terms, f.qual) == len(names) == 10
    assert column_terms(terms, f.qual) == [0, 1, 1, 2, 3, 4, 4, 5, 5, 6]
    x = f.to_coded([["MeCN", 60, "q"]])
    X = model_matrix(x, terms, f.qual)[0]
    # MeCN -> contrast (0, 1); Temp +1; Cat +1
    assert X.tolist() == [1, 0, 1, 1, 1, 0, 1, 0, 1, 1]
    with pytest.raises(TermError):
        expand_model(["Solvent^2"], 3, f.names, f.qual)
    assert ("Solvent^2" not in column_names(expand_model("quadratic", 3, f.names, f.qual), f.names, f.qual))


# --- designs --------------------------------------------------------------------------

def test_mixed_3x2_full_factorial_every_combination_once():
    f = FactorSet.from_dicts([SOLVENT, TEMP])
    d, diag = build_design(f, {"type": "full_factorial", "levels": 2, "center_points": 0,
                               "randomize": False, "model": "interaction"})
    rows = f.to_natural(d.coded)
    assert d.n_runs == 6
    assert sorted(map(tuple, rows)) == sorted(product(["Water", "EtOH", "MeCN"], [20.0, 60.0]))
    # 1 + 2 (Solvent) + 1 (Temp) + 2 (Solvent*Temp) columns
    assert diag["n_terms"] == 6 and not diag["singular"]


def test_centre_points_cycle_through_levels():
    d, _ = build_design(FactorSet.from_dicts([SOLVENT, TEMP]),
                        {"type": "full_factorial", "center_points": 4, "randomize": False, "model": "linear"})
    centre = d.coded[[i for i, t in enumerate(d.run_type) if t == "centre"]]
    assert centre[:, 0].tolist() == [-1.0, 0.0, 1.0, -1.0]
    assert centre[:, 1].tolist() == [0.0] * 4


@pytest.mark.parametrize("req", [{"type": "fractional_factorial", "p": 1},
                                 {"type": "plackett_burman"},
                                 {"type": "ccd"}, {"type": "box_behnken"}])
def test_two_level_and_rsm_designs_reject_multilevel_factor(req):
    f = FactorSet.from_dicts([SOLVENT, TEMP, {"name": "Time", "low": 1, "high": 2}])
    with pytest.raises(DesignError, match="levels|continuous"):
        build_design(f, req)


def test_d_optimal_with_three_level_factor_uses_every_level():
    f = FactorSet.from_dicts([SOLVENT, TEMP])
    d, diag = build_design(f, {"type": "d_optimal", "runs": 9, "model": "quadratic", "seed": 1,
                               "center_points": 0, "starts": 4})
    used = {r[0] for r in f.to_natural(d.coded)}
    assert used == {"Water", "EtOH", "MeCN"}
    assert set(np.round(d.coded[:, 1], 9)) <= {-1.0, 0.0, 1.0}
    assert diag["n_terms"] == 7 and not diag["singular"]   # 1 + 2 + 1 + 2 + 1


def test_candidate_designs_skip_two_level_designs():
    f = FactorSet.from_dicts([SOLVENT, TEMP, {"name": "Time", "low": 1, "high": 2}])
    for objective in ("screening", "robustness", "characterization", "rsm"):
        res = candidate_designs(f, objective, {"seed": 1, "starts": 1})
        keys = {c["key"] for c in res["candidates"]}
        assert not keys & {"frac_fac", "frac_fac_v", "pb", "ccf", "ccc", "bbd"}
        for c in res["candidates"]:
            assert c["request"]["type"] in ("full_factorial", "d_optimal")
            if c["key"] == "full_fac":
                assert c["design_runs"] == 12       # 3 x 2 x 2, every level kept
        skipped = {s["key"]: s["reason"] for s in res["skipped"]}
        if objective in ("screening", "robustness"):
            assert "more than 2 levels" in skipped["pb"]
        if objective != "rsm":
            # the mixed full factorial stands in for the 2-level fraction, every level kept
            full = next(c for c in res["candidates"] if c["key"] == "full_fac")
            assert full["label"] == "Full Fac (mixed levels)" and full["design_runs"] == 12


def test_coefficient_power_per_column():
    f = FactorSet.from_dicts([SOLVENT])
    d, _ = build_design(f, {"type": "full_factorial", "replicates": 2, "center_points": 0, "randomize": False})
    terms = expand_model("linear", 1, f.names, f.qual)
    pw = coefficient_power(d.coded, terms, categorical=f.qual)
    assert pw["df"] == 6 - 3 and len(pw["power"]) == 3 and np.isfinite(pw["min_power"])


# --- fit ------------------------------------------------------------------------------

def _one_way():
    f = fs3()
    levels = ["Water", "EtOH", "MeCN"]
    y = {"Water": [10.0, 12.0, 11.0], "EtOH": [20.0, 19.0], "MeCN": [5.0, 6.0, 7.0, 6.0]}
    nat = [[lv] for lv in levels for _ in y[lv]]
    yy = np.array([v for lv in levels for v in y[lv]])
    return f, f.to_coded(nat), yy, y


def test_mlr_reproduces_cell_means_and_level_effects():
    f, coded, yy, y = _one_way()
    terms = expand_model("linear", 1, f.names, f.qual)
    m = fit_response(coded, yy, terms, f.names, "Y", categorical=f.qual)
    means = {lv: float(np.mean(v)) for lv, v in y.items()}
    for lv, mu in means.items():
        assert m.predict(f.to_coded([[lv]]))[0] == pytest.approx(mu, abs=1e-12)
    grand = float(np.mean(list(means.values())))           # unweighted mean of the cell means
    assert m.coef[0] == pytest.approx(grand, abs=1e-12)
    assert [c["term"] for c in m.coefficients] == ["1", "Solvent[EtOH]", "Solvent[MeCN]"]
    eff = m.to_dict()["level_effects"]["Solvent"]
    for lv, mu in means.items():
        assert eff[lv] == pytest.approx(mu - grand, abs=1e-12)
    assert sum(eff.values()) == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize("k,r", [(3, 2), (3, 4), (4, 3), (6, 2)])
def test_reference_level_row_closed_form_balanced_one_way(k, r):
    """Balanced one-way layout, r runs per level: the effect of level i is its cell mean minus the
    grand mean, with variance sigma^2 (k - 1) / (k r) (closed form for every level, the reference
    included); sigma is estimated by the pooled within-level SD on k (r - 1) DF."""
    levels = [f"L{i}" for i in range(k)]
    f = FactorSet.from_dicts([{"name": "S", "kind": "categorical", "levels": levels}])
    rng = np.random.default_rng(10 * k + r)
    y = {lv: list(5.0 * i + rng.normal(0, 1.0, r)) for i, lv in enumerate(levels)}
    nat = [[lv] for lv in levels for _ in range(r)]
    yy = np.array([v for lv in levels for v in y[lv]])
    m = fit_response(f.to_coded(nat), yy, expand_model("linear", 1, f.names, f.qual), f.names, "Y",
                     categorical=f.qual)
    grand = float(np.mean(yy))
    df = k * (r - 1)
    s = np.sqrt(sum(np.sum((np.array(v) - np.mean(v)) ** 2) for v in y.values()) / df)
    se = s * np.sqrt((k - 1) / (k * r))
    tq = stats.t.ppf(0.975, df)
    ref, = m.reference_coefficients
    eff = float(np.mean(y["L0"])) - grand
    assert (ref["term"], ref["factor"], ref["level"], ref["after"]) == ("S[L0]", "S", "L0", k - 1)
    assert ref["coef"] == pytest.approx(eff, abs=1e-11)
    assert ref["se"] == pytest.approx(se, rel=1e-10)
    assert ref["ci_low"] == pytest.approx(eff - tq * se, abs=1e-10)
    assert ref["ci_high"] == pytest.approx(eff + tq * se, abs=1e-10)
    assert ref["p"] == pytest.approx(2 * stats.t.sf(abs(eff) / se, df), rel=1e-8, abs=1e-300)
    for c in m.coefficients[1:]:                     # every level has the same SE when balanced
        assert c["se"] == pytest.approx(se, rel=1e-10)
    assert ref["coef"] == m.to_dict()["level_effects"]["S"]["L0"]     # same number, bit for bit


def test_reference_row_equals_refit_with_another_reference():
    """Independent check on unbalanced data with a quantitative factor and an interaction: the
    level effects (level mean minus the mean of the level means, at Temp = 0 coded) do not depend on
    which level is the reference. Refitting with Water moved to the end makes Water an ordinary
    coefficient; its coefficient, SE, CI and p must equal the reference row of the first fit."""
    rng = np.random.default_rng(7)
    first = FactorSet.from_dicts([SOLVENT, TEMP])
    moved = FactorSet.from_dicts([{**SOLVENT, "levels": ["EtOH", "MeCN", "Water"]}, TEMP])
    nat = [[s, t] for s in SOLVENT["levels"] for t in (20, 40, 60) for _ in range(1 + (s == "MeCN"))]
    nat += [["Water", 30], ["EtOH", 50]]
    eff = {"Water": 0.0, "EtOH": 4.0, "MeCN": -2.0}
    yy = np.array([50 + eff[s] + 0.1 * t + 0.05 * t * (s == "EtOH") + rng.normal(0, 0.5) for s, t in nat])
    fits = []
    for fs in (first, moved):
        terms = expand_model("interaction", 2, fs.names, fs.qual)
        fits.append(fit_response(fs.to_coded(nat), yy, terms, fs.names, "Y", categorical=fs.qual))
    ref, = fits[0].reference_coefficients
    assert ref["term"] == "Solvent[Water]"
    water = next(c for c in fits[1].coefficients if c["term"] == "Solvent[Water]")
    for key in ("coef", "se", "ci_low", "ci_high", "p"):
        assert ref[key] == pytest.approx(water[key], rel=1e-9, abs=1e-12), key
    assert fits[1].reference_coefficients[0]["term"] == "Solvent[EtOH]"
    etoh = next(c for c in fits[0].coefficients if c["term"] == "Solvent[EtOH]")
    assert fits[1].reference_coefficients[0]["se"] == pytest.approx(etoh["se"], rel=1e-9)


def test_two_level_factor_has_no_reference_row_and_keeps_its_keys():
    f = FactorSet.from_dicts([{"name": "S", "kind": "categorical", "levels": ["a", "b"]}, TEMP])
    nat = [[s, t] for s in "ab" for t in (20, 40, 60)]
    yy = np.array([1.0, 2.0, 4.0, 2.0, 3.5, 3.0])
    m = fit_response(f.to_coded(nat), yy, expand_model("linear", 2, f.names, f.qual), f.names, "Y",
                     categorical=f.qual)
    assert m.reference_coefficients == []
    assert "reference_coefficients" not in m.to_dict()


def test_reference_row_survives_the_model_dict_and_pls_uses_the_same_effect():
    f, coded, yy, _ = _one_way()
    terms = expand_model("linear", 1, f.names, f.qual)
    m = fit_response(coded, yy, terms, f.names, "Y", categorical=f.qual)
    d = json.loads(json.dumps(_clean(m.to_dict())))
    assert d["reference_coefficients"] == m.reference_coefficients
    assert ResponseModel.from_dict(d, f.names).reference_coefficients == m.reference_coefficients
    pls = fit_response(coded, yy, terms, f.names, "Y", method="pls", n_components=1, categorical=f.qual)
    ref, = pls.reference_coefficients
    assert ref["coef"] == pls.to_dict()["level_effects"]["Solvent"]["Water"]
    # MLR-type covariance (X'X)^-1 scaled by the PLS model's own residual SD
    assert ref["se"] / pls.s_residual == pytest.approx(m.reference_coefficients[0]["se"] / m.s_residual, rel=1e-12)


def test_anova_df_k_minus_1_and_matches_one_way_anova():
    f, coded, yy, y = _one_way()
    m = fit_response(coded, yy, expand_model("linear", 1, f.names, f.qual), f.names, "Y", categorical=f.qual)
    reg = m.anova["regression"]
    assert reg["df"] == 2                                    # k - 1
    assert m.anova["residual"]["df"] == len(yy) - 3
    ref = stats.f_oneway(*y.values())                        # independent reference (tests only)
    assert reg["F"] == pytest.approx(ref.statistic, rel=1e-10)
    assert reg["p"] == pytest.approx(ref.pvalue, rel=1e-8)


def test_pls_and_refinement_with_multilevel_factor():
    f = FactorSet.from_dicts([SOLVENT, TEMP])
    d, _ = build_design(f, {"type": "full_factorial", "levels": 3, "replicates": 2, "center_points": 0,
                            "randomize": False})
    nat = f.to_natural(d.coded)
    eff = {"Water": 0.0, "EtOH": 4.0, "MeCN": -2.0}
    rng = np.random.default_rng(3)
    y = np.array([50 + eff[s] + 0.1 * t + rng.normal(0, 0.3) for s, t in nat])
    terms = expand_model("interaction", 2, f.names, f.qual)
    pls = fit_response(d.coded, y, terms, f.names, "Y", method="pls", categorical=f.qual)
    assert set(pls.vip) == {"Solvent[EtOH]", "Solvent[MeCN]", "Temp", "Solvent[EtOH]*Temp", "Solvent[MeCN]*Temp"}
    model, hist = backward_eliminate(d.coded, y, terms, f.names, "Y", tolerance=0.01, categorical=f.qual)
    removed = [h["removed"] for h in hist[1:]]
    assert removed == ["Solvent*Temp"]                       # the whole term, both columns at once
    assert model.terms == [(), (0,), (1,)]
    assert len(model.coef) == 4


def test_model_roundtrip_through_dict():
    f, coded, yy, _ = _one_way()
    m = fit_response(coded, yy, expand_model("linear", 1, f.names, f.qual), f.names, "Y", categorical=f.qual)
    d = json.loads(json.dumps(_clean(m.to_dict())))
    m2 = ResponseModel.from_dict(d, f.names)                 # levels from the stored key
    assert np.allclose(m2.predict(coded), m.predict(coded), atol=1e-12)


# --- optimiser and Monte Carlo ---------------------------------------------------------

class _Closed:
    """Y = mean(level) - (Temp - 0.2)^2 in coded units (closed form)."""

    def __init__(self, means):
        self.means = means
        self.df_residual, self.s_residual = 0, float("nan")

    def predict(self, x):
        x = np.atleast_2d(x)
        lv = np.rint((x[:, 0] + 1)).astype(int)
        return np.array(self.means)[lv] - (x[:, 1] - 0.2) ** 2


def test_optimizer_picks_level_with_best_mean():
    f = FactorSet.from_dicts([SOLVENT, TEMP])
    model = _Closed([3.0, 7.0, 5.0])                         # EtOH (middle level) is best
    g = [Goal.from_dict("Y", {"goal": "maximize", "low": 0, "target": 8})]
    res = optimize({"Y": model}, g, 2, categorical=f.qual)
    assert f.to_natural(np.asarray(res["x_coded"]))[0][0] == "EtOH"
    assert res["x_coded"][1] == pytest.approx(0.2, abs=1e-4)
    assert {round(s["x"][0], 9) for s in res["starts"]} == {-1.0, 0.0, 1.0}
    # fixed at a non-best level: the optimiser respects it
    res = optimize({"Y": model}, g, 2, categorical=f.qual, fixed={0: 1.0})
    assert res["x_coded"][0] == 1.0
    with pytest.raises(ValueError, match="levels"):
        optimize({"Y": model}, g, 2, categorical=f.qual, fixed={0: 0.5})


def test_monte_carlo_holds_multilevel_factor_at_its_level():
    f = FactorSet.from_dicts([SOLVENT, TEMP])
    model = _Closed([3.0, 7.0, 5.0])
    specs = {"Y": {"low": 6.0, "high": None}}
    at = lambda lv: probability_of_failure({"Y": model}, specs, f, [lv, 44.0], n=500, seed=1)
    assert at("EtOH")["probability_of_failure"] == 0.0
    assert at("MeCN")["probability_of_failure"] == 1.0
    with pytest.raises(ValueError):
        probability_of_failure({"Y": model}, specs, f, ["EtOH", 44.0], {"Solvent": {"type": "uniform", "half_width": 1}})


# --- CLI end to end -------------------------------------------------------------------

def test_cli_design_fit_optimize_three_level(tmp_path):
    factors = [SOLVENT, TEMP]
    (tmp_path / "d.json").write_text(json.dumps({"factors": factors, "design": {
        "type": "full_factorial", "levels": 3, "replicates": 2, "center_points": 0, "randomize": False}}))
    assert main(["design", "--config", str(tmp_path / "d.json"), "--out", str(tmp_path / "d.csv")]) == 0
    with open(tmp_path / "d.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 18 and {r["Solvent"] for r in rows} == {"Water", "EtOH", "MeCN"}
    eff = {"Water": 1.0, "EtOH": 6.0, "MeCN": 2.0}
    with open(tmp_path / "data.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Solvent", "Temp", "Y"])
        for i, r in enumerate(rows):
            t = (float(r["Temp"]) - 40) / 20
            w.writerow([r["Solvent"], r["Temp"], eff[r["Solvent"]] - (t - 0.2) ** 2 + 0.01 * (-1) ** i])
    (tmp_path / "f.json").write_text(json.dumps({"factors": factors, "responses": ["Y"], "model": "quadratic"}))
    assert main(["fit", "--config", str(tmp_path / "f.json"), "--data", str(tmp_path / "data.csv"),
                 "--out", str(tmp_path / "m.json")]) == 0
    mdl = json.loads((tmp_path / "m.json").read_text())
    r = mdl["responses"]["Y"]
    assert r["anova"]["regression"]["df"] == len(r["coef"]) - 1 == 6  # 2 + 1 + 2 (Solvent*Temp) + 1
    assert set(r["level_effects"]["Solvent"]) == {"Water", "EtOH", "MeCN"}
    ref, = r["reference_coefficients"]                                  # the fit output carries the row
    assert (ref["term"], ref["after"]) == ("Solvent[Water]", 2) and ref["se"] > 0
    assert ref["coef"] == r["level_effects"]["Solvent"]["Water"]
    assert ref["ci_low"] < ref["coef"] < ref["ci_high"]
    (tmp_path / "o.json").write_text(json.dumps({
        "goals": {"Y": {"goal": "maximize", "low": 0, "target": 7}},
        "monte_carlo": {"n": 200, "seed": 1, "distributions": {"Temp": {"type": "normal", "sd": 0.5}}}}))
    assert main(["optimize", "--model", str(tmp_path / "m.json"), "--config", str(tmp_path / "o.json"),
                 "--out", str(tmp_path / "r.json")]) == 0
    res = json.loads((tmp_path / "r.json").read_text())
    assert res["x_natural"]["Solvent"] == "EtOH"
    assert res["x_natural"]["Temp"] == pytest.approx(44.0, abs=0.5)
    assert "monte_carlo" in res
    (tmp_path / "o2.json").write_text(json.dumps({"goals": {"Y": {"goal": "maximize", "low": 0, "target": 7}},
                                                  "fixed": {"Solvent": "MeCN"}}))
    assert main(["optimize", "--model", str(tmp_path / "m.json"), "--config", str(tmp_path / "o2.json"),
                 "--out", str(tmp_path / "r2.json")]) == 0
    assert json.loads((tmp_path / "r2.json").read_text())["x_natural"]["Solvent"] == "MeCN"


def test_cli_rejects_fraction_with_multilevel_factor(tmp_path, capsys):
    (tmp_path / "d.json").write_text(json.dumps({"factors": [SOLVENT, TEMP, {"name": "T2", "low": 0, "high": 1}],
                                                 "design": {"type": "fractional_factorial", "p": 1}}))
    assert main(["design", "--config", str(tmp_path / "d.json"), "--out", str(tmp_path / "d.csv")]) == 2
    assert "more than 2 levels" in capsys.readouterr().err
