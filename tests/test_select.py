"""Candidate designs (design wizard), DF breakdown and the ``include`` column of ``fit``."""

import csv
import json

import numpy as np
import pytest

from doe.cli import CLIError, include_flag, main as cli_main
from doe.design import build_design
from doe.design.diagnostics import df_breakdown
from doe.design.select import OBJECTIVES, WORK_BUDGET, candidate_designs
from doe.factors import FactorSet
from doe.fit import fit_response
from doe.terms import expand_model


def _fs(k, categorical=False):
    items = [{"name": f"X{i}", "low": 0, "high": 1} for i in range(k)]
    if categorical:
        items[-1] = {"name": items[-1]["name"], "kind": "categorical", "levels": ["A", "B"]}
    return FactorSet.from_dicts(items)


# --- DF breakdown --------------------------------------------------------------
def test_df_breakdown_ccf_three_factors_closed_form():
    """CCF, k = 3, 3 centre points: n = 8 + 6 + 3 = 17, p = 10 (quadratic), residual 7,
    pure error 3 - 1 = 2 (only the centre is replicated), lack of fit 7 - 2 = 5."""
    design, diag = build_design(_fs(3), {"type": "ccd", "variant": "ccf", "center_points": 3, "model": "quadratic"})
    df = df_breakdown(design.coded, diag["n_terms"])
    assert (df["n"], df["n_terms"], df["model"], df["residual"], df["pure_error"], df["lack_of_fit"]) == \
        (17, 10, 9, 7, 2, 5)


def test_df_breakdown_replicated_factorial():
    # 2^2 replicated twice, linear (p = 3): n = 8, 4 distinct points -> PE 4, residual 5, LOF 1
    design, diag = build_design(_fs(2), {"type": "full_factorial", "center_points": 0, "replicates": 2,
                                         "model": "linear"})
    df = df_breakdown(design.coded, diag["n_terms"])
    assert (df["n"], df["residual"], df["pure_error"], df["lack_of_fit"], df["distinct"]) == (8, 5, 4, 1, 4)


def test_df_breakdown_agrees_with_the_fit_anova():
    """Independent check: the ANOVA of a fit on the same design splits the residual DF the
    same way (doe.fit computes pure error from replicated settings on its own)."""
    fs = _fs(3)
    design, diag = build_design(fs, {"type": "ccd", "variant": "ccf", "center_points": 3, "model": "quadratic",
                                     "seed": 3})
    y = np.random.default_rng(0).normal(size=design.n_runs)
    terms = expand_model("quadratic", 3, fs.names)
    anova = fit_response(design.coded, y, terms, fs.names).to_dict()["anova"]
    df = df_breakdown(design.coded, len(terms))
    assert anova["residual"]["df"] == df["residual"]
    assert anova["pure_error"]["df"] == df["pure_error"] and anova["lack_of_fit"]["df"] == df["lack_of_fit"]


# --- candidate designs ---------------------------------------------------------
EXPECTED = {  # objective -> candidate keys offered for 5 continuous factors, in preference order
    "screening": ["frac_fac", "pb", "d_optimal"],
    "characterization": ["frac_fac_v", "full_fac", "d_optimal"],
    "rsm": ["ccf", "ccc", "bbd", "d_optimal"],
    "robustness": ["frac_fac", "pb"],
}


@pytest.mark.parametrize("objective", OBJECTIVES)
def test_candidate_sets_and_grouping_per_objective(objective):
    res = candidate_designs(_fs(5), objective, {"center_points": 3})
    keys = [c["key"] for c in res["candidates"]]
    assert sorted(keys) == sorted(EXPECTED[objective]) and not res["skipped"]
    groups = [c["group"] for c in res["candidates"]]
    assert groups.count("recommended") == 1 and groups[0] == "recommended"
    assert groups == sorted(groups, key=["recommended", "alternative", "not_met"].index)
    # the recommended one is the first in preference order within twice the smallest run count
    met = [c for c in res["candidates"] if c["group"] != "not_met"]
    smallest = min(c["total_runs"] for c in met)
    first = next(k for k in EXPECTED[objective]
                 if any(c["key"] == k and c["total_runs"] <= 2 * smallest for c in met))
    assert res["recommended"] == first
    for c in res["candidates"]:
        rebuilt, diag = build_design(_fs(5), c["request"])  # the request reproduces the row
        assert rebuilt.n_runs == c["total_runs"]
        assert diag["avg_pred_variance"] == pytest.approx(c["i_optimality"], rel=1e-12)
        assert c["df"]["residual"] == c["total_runs"] - c["df"]["n_terms"]


def test_rsm_three_factors_recommends_ccf_with_published_run_counts():
    res = candidate_designs(_fs(3), "rsm", {"center_points": 3})
    by = {c["key"]: c for c in res["candidates"]}
    assert res["recommended"] == "ccf" and res["model"] == "quadratic"
    assert by["ccf"]["total_runs"] == 17 and by["ccc"]["total_runs"] == 17 and by["bbd"]["total_runs"] == 15
    assert by["ccf"]["design_runs"] == 14 and by["d_optimal"]["design_runs"] == 13  # 10 terms + 3
    assert by["ccf"]["df"]["pure_error"] == 2 and by["ccf"]["df"]["lack_of_fit"] == 5
    # rotatable CCC predicts more evenly than the face-centred one (smaller I-criterion)
    assert by["ccc"]["i_optimality"] < by["ccf"]["i_optimality"]


def test_inapplicable_candidates_are_skipped_not_raised():
    res = candidate_designs(_fs(2), "rsm")
    assert [s["key"] for s in res["skipped"]] == ["bbd"]  # Box-Behnken needs 3 factors
    res = candidate_designs(_fs(3, categorical=True), "rsm")
    assert {s["key"] for s in res["skipped"]} == {"ccf", "ccc", "bbd"}
    assert [c["key"] for c in res["candidates"]] == ["d_optimal"]
    res = candidate_designs(_fs(3), "rsm", {"constraints": [{"coefficients": {"X0": 1, "X1": 1}, "rhs": 1.5}]})
    assert [c["key"] for c in res["candidates"]] == ["d_optimal"]
    assert res["candidates"][0]["request"]["constraints"]


def test_criteria_filters_move_candidates_to_not_met():
    res = candidate_designs(_fs(3), "rsm", {"max_runs": 16})
    by = {c["key"]: c for c in res["candidates"]}
    assert by["ccf"]["group"] == "not_met" and by["ccc"]["group"] == "not_met"
    assert res["recommended"] == "bbd"
    # a quadratic model on 2-level screening designs cannot be estimated
    res = candidate_designs(_fs(4), "screening", {"model": "quadratic"})
    by = {c["key"]: c for c in res["candidates"]}
    assert by["pb"]["group"] == "not_met" and "singular" in by["pb"]["not_met"][0]
    assert by["d_optimal"]["group"] == "recommended"
    res = candidate_designs(_fs(3), "rsm", {"min_df": 8})
    assert all(c["group"] == "not_met" for c in res["candidates"]) and res["recommended"] is None


def test_eight_factor_quadratic_d_optimal_stays_within_budget():
    res = candidate_designs(_fs(8), "rsm")
    d = next(c for c in res["candidates"] if c["key"] == "d_optimal")
    p = d["df"]["n_terms"]
    assert p == 45 and d["request"]["starts"] == 1
    assert 3 ** 8 * d["request"]["runs"] * p * d["request"]["starts"] <= WORK_BUDGET


def test_cli_designs_equals_function(tmp_path):
    cfg = {"factors": [{"name": "A", "low": 0, "high": 10}, {"name": "B", "low": 1, "high": 2},
                       {"name": "C", "low": -1, "high": 1}], "objective": "rsm", "options": {"center_points": 4}}
    (tmp_path / "c.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli_main(["designs", "--config", str(tmp_path / "c.json"), "--out", str(tmp_path / "o.json")]) == 0
    out = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    ref = candidate_designs(FactorSet.from_dicts(cfg["factors"]), "rsm", cfg["options"])
    assert [c["key"] for c in out["candidates"]] == [c["key"] for c in ref["candidates"]]
    for a, b in zip(out["candidates"], ref["candidates"]):
        assert a["total_runs"] == b["total_runs"] and a["df"] == b["df"] and a["group"] == b["group"]
        assert a["i_optimality"] == pytest.approx(b["i_optimality"], abs=1e-12)
    assert out["candidates"][0]["total_runs"] == 18  # CCF 8 + 6 + 4 centre points


# --- include column --------------------------------------------------------------
def _write(path, rows, header):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def test_fit_include_column_equals_fit_on_the_subset(tmp_path):
    rng = np.random.default_rng(5)
    design, _ = build_design(_fs(2), {"type": "ccd", "variant": "ccf", "center_points": 3, "seed": 1})
    x = design.coded
    y = 3 + 2 * x[:, 0] - x[:, 1] + 0.5 * x[:, 0] ** 2 + rng.normal(0, 0.1, len(x))
    y[2] += 40.0  # an outlier the user excludes
    include = ["1"] * len(x)
    include[2] = "hariç"
    rows = [[a, b, v, inc] for (a, b), v, inc in zip(x, y, include)]
    _write(tmp_path / "all.csv", rows, ["X0", "X1", "Y", "include"])
    _write(tmp_path / "sub.csv", [r[:3] for i, r in enumerate(rows) if i != 2], ["X0", "X1", "Y"])
    cfg = {"factors": [{"name": "X0", "low": -1, "high": 1}, {"name": "X1", "low": -1, "high": 1}],
           "responses": ["Y"], "model": "quadratic"}
    (tmp_path / "fit.json").write_text(json.dumps(cfg), encoding="utf-8")
    for data, out in (("all.csv", "m1.json"), ("sub.csv", "m2.json")):
        assert cli_main(["fit", "--config", str(tmp_path / "fit.json"), "--data", str(tmp_path / data),
                         "--out", str(tmp_path / out)]) == 0
    m1 = json.loads((tmp_path / "m1.json").read_text())
    m2 = json.loads((tmp_path / "m2.json").read_text())
    assert m1["excluded_rows"] == [3] and "excluded_rows" not in m2
    np.testing.assert_allclose(m1["responses"]["Y"]["coef"], m2["responses"]["Y"]["coef"], atol=1e-12)
    assert m1["responses"]["Y"]["summary"]["Q2"] == pytest.approx(m2["responses"]["Y"]["summary"]["Q2"], abs=1e-12)
    assert m1["design_coded"] == m2["design_coded"]
    # the outlier really moved the fit: without 'include' the coefficients differ
    _write(tmp_path / "noinc.csv", [r[:3] for r in rows], ["X0", "X1", "Y"])
    assert cli_main(["fit", "--config", str(tmp_path / "fit.json"), "--data", str(tmp_path / "noinc.csv"),
                     "--out", str(tmp_path / "m3.json")]) == 0
    m3 = json.loads((tmp_path / "m3.json").read_text())
    assert not np.allclose(m3["responses"]["Y"]["coef"], m2["responses"]["Y"]["coef"], atol=1e-3)


def test_include_flag_turkish_casing():
    # Caps Lock on a Turkish keyboard gives 'İ'; str.lower() would leave 'i' + U+0307.
    # include_flag is the one parser behind the CLI column, GUI import and GUI typing/paste.
    for v in ("Dahil", "dahil", "DAHIL", "DAHİL", " dahil "):
        assert include_flag(v) is True, v
    for v in ("Hariç", "hariç", "HARIÇ", "HARİÇ", "HARIC", "HAYIR", "HAYİR"):
        assert include_flag(v) is False, v


def test_include_flag_values_and_errors(tmp_path):
    for v in (None, "", "1", "true", "Incl", "Dahil", "EVET", 1, 1.0, True):
        assert include_flag(v) is True, v
    for v in ("0", "false", "excl", "Hariç", "HARIÇ", "no", 0, 0.0, False):
        assert include_flag(v) is False, v
    for v in ("maybe", 2, "-1"):
        with pytest.raises(CLIError):
            include_flag(v)
    _write(tmp_path / "d.csv", [[0, 1, "0"], [1, 2, "excl"]], ["A", "Y", "include"])
    (tmp_path / "f.json").write_text(json.dumps({"factors": [{"name": "A", "low": 0, "high": 1}],
                                                 "responses": ["Y"], "model": "linear"}), encoding="utf-8")
    assert cli_main(["fit", "--config", str(tmp_path / "f.json"), "--data", str(tmp_path / "d.csv"),
                     "--out", str(tmp_path / "m.json")]) == 2


def test_a_factor_or_response_named_include_is_rejected(tmp_path):
    """[N5] 'include' is the include/exclude column: as a factor or response name it would be
    read as the flag. The CLI refuses it, the GUI project validation too."""
    from doe_gui.project import Project

    _write(tmp_path / "d.csv", [[0, 1], [1, 2], [1, 3], [0, 1.2]], ["include", "Y"])  # valid 0/1 flags
    (tmp_path / "f.json").write_text(json.dumps({"factors": [{"name": "include", "low": 0, "high": 1}],
                                                 "responses": ["Y"], "model": "linear"}), encoding="utf-8")
    assert cli_main(["fit", "--config", str(tmp_path / "f.json"), "--data", str(tmp_path / "d.csv"),
                     "--out", str(tmp_path / "m.json")]) == 2
    assert not (tmp_path / "m.json").exists()
    p = Project()
    p.factors = [{"name": "include", "kind": "continuous", "low": 0, "high": 1}]
    p.responses = [{"name": "exp_name"}]
    assert any("ayrılmış" in e for e in p.validate_factors())
    assert any("ayrılmış" in e for e in p.validate_responses())


# --- power (1.3 increment B) -------------------------------------------------------------
from scipy import stats  # noqa: E402 - tests only: the independent reference

from doe.design.diagnostics import coefficient_power  # noqa: E402


def _ref_power(df, delta, alpha=0.05):
    t = stats.t.ppf(1 - alpha / 2, df)
    return stats.nct.sf(t, df, delta) + stats.nct.cdf(-t, df, delta)


@pytest.mark.parametrize("kind,request_", [
    ("ccf", {"type": "ccd", "variant": "ccf", "center_points": 3, "model": "quadratic"}),
    ("full", {"type": "full_factorial", "levels": 2, "center_points": 2, "model": "interaction"}),
    ("dopt", {"type": "d_optimal", "runs": 14, "levels": 3, "center_points": 1, "model": "quadratic", "seed": 3}),
])
def test_coefficient_power_matches_scipy_stats_nct(kind, request_):
    """Each term's power == the two-sided noncentral-t power from scipy.stats, with
    delta = 1 / sqrt(diag((X'X)^-1)) and df = n - p (residual DF of df_breakdown)."""
    fs = _fs(3)
    design, diag = build_design(fs, {**request_, "randomize": False})
    terms = expand_model(request_["model"], 3, fs.names)
    res = coefficient_power(design.coded, terms)
    X = np.column_stack([np.prod(design.coded[:, list(t)], axis=1) if t else np.ones(len(design.coded))
                         for t in terms])
    c = np.diag(np.linalg.inv(X.T @ X))
    df = df_breakdown(design.coded, len(terms))["residual"]
    assert res["df"] == df > 0
    ref = [_ref_power(df, 1 / np.sqrt(cj)) for cj in c]
    np.testing.assert_allclose(res["power"], ref, rtol=0, atol=1e-9)
    assert res["min_power"] == pytest.approx(min(ref[1:]), abs=1e-9)


def test_power_closed_form_orthogonal_design():
    """2^3 full factorial with 2 replicates, main effects model: X'X = 16 I, so delta = 4 for
    every term and df = 16 - 4 = 12."""
    fs = _fs(3)
    design, _ = build_design(fs, {"type": "full_factorial", "levels": 2, "center_points": 0, "replicates": 2,
                                  "model": "linear", "randomize": False})
    res = coefficient_power(design.coded, expand_model("linear", 3))
    assert res["df"] == 12
    np.testing.assert_allclose(res["power"], [_ref_power(12, 4.0)] * 4, atol=1e-12)


def test_power_tends_to_alpha_and_grows_with_runs():
    fs = _fs(3)
    design, _ = build_design(fs, {"type": "ccd", "variant": "ccf", "center_points": 3, "model": "quadratic",
                                  "randomize": False})
    terms = expand_model("quadratic", 3)
    for alpha in (0.05, 0.10):
        tiny = coefficient_power(design.coded, terms, alpha=alpha, effect=1e-9)
        np.testing.assert_allclose(tiny["power"], alpha, atol=1e-7)
    effects = [coefficient_power(design.coded, terms, effect=e)["min_power"] for e in (0.25, 0.5, 1, 2)]
    assert effects == sorted(effects) and effects[-1] < 1
    by_n = []
    for reps in (1, 2, 3):
        d, _ = build_design(fs, {"type": "ccd", "variant": "ccf", "center_points": 3, "replicates": reps,
                                 "model": "quadratic", "randomize": False})
        by_n.append(coefficient_power(d.coded, terms)["min_power"])
    assert by_n[0] < by_n[1] < by_n[2]
    # no residual DF / singular: no power
    sat, _ = build_design(fs, {"type": "full_factorial", "levels": 2, "center_points": 0, "model": "interaction"})
    assert np.isnan(coefficient_power(sat.coded, expand_model("quadratic", 3))["min_power"])
    assert np.isnan(coefficient_power(sat.coded[:7], expand_model("interaction", 3))["min_power"])


def test_candidate_power_column_and_min_power_filter(tmp_path):
    fs = _fs(3)
    res = candidate_designs(fs, "rsm", {"center_points": 3})
    for c in res["candidates"]:
        d, _ = build_design(fs, c["request"])
        ref = coefficient_power(d.coded, expand_model(c["model"], 3, fs.names))["min_power"]
        assert c["power"] == pytest.approx(100 * ref, abs=1e-9)
    powers = sorted(c["power"] for c in res["candidates"])
    limit = (powers[0] + powers[-1]) / 2
    filt = candidate_designs(fs, "rsm", {"center_points": 3, "min_power": limit})
    for c in filt["candidates"]:
        low = c["power"] < limit
        assert (c["group"] == "not_met") == low or (not low and c["group"] == "not_met" and c["not_met"])
        if low:
            assert any(x.startswith("power") for x in c["not_met"])
    assert any(c["group"] == "not_met" for c in filt["candidates"])
    assert filt["recommended"] is not None and \
        next(c for c in filt["candidates"] if c["key"] == filt["recommended"])["power"] >= limit
    # the CLI 'designs' summary carries the power too
    (tmp_path / "c.json").write_text(json.dumps({"factors": fs.to_dicts(), "objective": "rsm",
                                                 "options": {"center_points": 3}}), encoding="utf-8")
    assert cli_main(["designs", "--config", str(tmp_path / "c.json"), "--out", str(tmp_path / "o.json")]) == 0
    out = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert [c["power"] for c in out["candidates"]] == pytest.approx([c["power"] for c in res["candidates"]])
