"""Linear constraints (doe.constraints): validation, candidate region, designs, optimiser,
Monte Carlo and the CLI. Known results: closed-form candidate counts, the analytic
constrained optimum of a quadratic (KKT), the exact share of Monte Carlo samples outside a
constraint (same MT19937 stream)."""

import json
from itertools import product

import numpy as np
import pytest

from doe import cli
from doe.constraints import (MAX_CONSTRAINTS, ConstraintError, feasible, interior_point, matrices, retraction,
                             to_coded, validate)
from doe.design import DesignError, build_design
from doe.design.diagnostics import SingularDesignError
from doe.design.optimal import boundary_points, candidate_grid, region_candidates
from doe.design.select import candidate_designs
from doe.factors import Factor, FactorSet
from doe.optimize import Goal, GoalError, optimize, probability_of_failure
from doe.terms import expand_model

AB = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10)])


def _le(rhs, **coefs):
    return {"coefficients": coefs, "type": "<=", "rhs": rhs}


# --- validation ---------------------------------------------------------------

@pytest.mark.parametrize("items, match", [
    ({"coefficients": {"A": 1}}, "list"),
    (["x"], "object"),
    ([{"coefficients": {"A": 1}, "rhs": 1, "op": "<"}], "unknown keys"),
    ([{"coefficients": {}, "rhs": 1}], "non-empty"),
    ([{"coefficients": {"Z": 1}, "rhs": 1}], "not a factor"),
    ([{"coefficients": {"A": "1"}, "rhs": 1}], "number"),
    ([{"coefficients": {"A": True}, "rhs": 1}], "number"),
    ([{"coefficients": {"A": float("nan")}, "rhs": 1}], "finite"),
    ([{"coefficients": {"A": 0, "B": 0}, "rhs": 1}], "every coefficient is 0"),
    ([{"coefficients": {"A": 1}, "type": "<", "rhs": 1}], "'<=' or '>='"),
    ([{"coefficients": {"A": 1}}], "rhs"),
    ([{"coefficients": {"A": 1, "B": 1}, "rhs": -1}], "no point inside"),
    ([_le(5, A=1)] * (MAX_CONSTRAINTS + 1), "at most"),
])
def test_malformed_constraints_are_rejected(items, match):
    with pytest.raises(ConstraintError, match=match):
        validate(AB, items)


def test_qualitative_factor_cannot_carry_a_coefficient():
    fs = FactorSet([Factor("A", 0, 10), Factor("C", kind="categorical", levels=("x", "y", "z"))])
    with pytest.raises(ConstraintError, match="qualitative"):
        validate(fs, [_le(5, A=1, C=1)])


def test_coding_matches_natural_inequality():
    # 2 A + B <= 20 (natural) <=> 2(5 + 5a) + (5 + 5b) <= 20 <=> 10 a + 5 b <= 5 (coded)
    (a, b), = to_coded(AB, [_le(20, A=2, B=1)])
    assert np.allclose(a, [10, 5]) and b == pytest.approx(5)
    # >= flips the sign: A >= 4 <=> -(5 a) <= -(4 - 5) = 1
    (a, b), = to_coded(AB, [{"coefficients": {"A": 1}, "type": ">=", "rhs": 4}])
    assert np.allclose(a, [-5, 0]) and b == pytest.approx(1)


# --- candidate region -----------------------------------------------------------

@pytest.mark.parametrize("levels, c", [(3, 10), (3, 12), (5, 10), (5, 13), (4, 15)])
def test_grid_filter_count_is_closed_form(levels, c):
    """A + B <= c on an L-level grid over [0, 10]^2: the grid values are 10 i / (L - 1), so the
    feasible pairs are those with i + j <= floor(c (L - 1) / 10), counted directly."""
    cons = to_coded(AB, [_le(c, A=1, B=1)])
    grid = candidate_grid(2, expand_model("linear", 2), levels)
    kept = grid[feasible(grid, cons)]
    m = int(np.floor(c * (levels - 1) / 10 + 1e-12))
    expected = sum(1 for i, j in product(range(levels), repeat=2) if i + j <= m)
    assert kept.shape[0] == expected


def test_boundary_points_are_the_grid_line_cuts():
    """A + B <= 12 on the 3-level grid {0, 5, 10}: the plane cuts the lines A = 5 (B = 7),
    A = 10 (B = 2), B = 5 (A = 7), B = 10 (A = 2) - the region's corners (10, 2) and (2, 10)
    and two edge points; nothing else is feasible and new."""
    cons = to_coded(AB, [_le(12, A=1, B=1)])
    grid = candidate_grid(2, expand_model("quadratic", 2))
    extra = AB.to_natural(boundary_points(grid, cons))
    assert sorted(tuple(round(v, 9) for v in r) for r in extra) == [(2, 5), (2, 10), (5, 7), (7, 5), (10, 2)][:0] + \
        sorted([(5.0, 7.0), (10.0, 2.0), (7.0, 5.0), (2.0, 10.0)])
    region = region_candidates(2, expand_model("quadratic", 2), constraints=cons)
    assert region.shape[0] == 6 + 4  # 6 feasible grid points (i + j <= 2) + 4 cuts
    assert np.all(feasible(region, cons))


def test_user_candidates_are_filtered_not_extended():
    cons = to_coded(AB, [_le(12, A=1, B=1)])
    user = np.array([[-1, -1], [1, 1], [0, 0]], dtype=float)
    assert region_candidates(2, expand_model("linear", 2), candidates=user, constraints=cons).shape[0] == 2


# --- designs ------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["d_optimal", "i_optimal"])
def test_every_optimal_run_satisfies_every_constraint(kind):
    fs = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10), Factor("C", 20, 80)])
    cons = [_le(12, A=1, B=1), {"coefficients": {"A": 1, "C": 0.1}, "type": ">=", "rhs": 4}]
    d, diag = build_design(fs, {"type": kind, "model": "quadratic", "runs": 14, "seed": 3, "center_points": 2,
                                "constraints": cons})
    nat = np.array(fs.to_natural(d.coded), dtype=float)
    assert np.all(nat[:, 0] + nat[:, 1] <= 12 + 1e-9)
    assert np.all(nat[:, 0] + 0.1 * nat[:, 2] >= 4 - 1e-9)
    assert not diag["singular"]


def test_infeasible_box_centre_moves_centre_points_to_region_mean():
    cons = [{"coefficients": {"A": 1, "B": 1}, "type": ">=", "rhs": 14}]   # centre (5, 5) is outside
    d, _ = build_design(AB, {"type": "d_optimal", "model": "linear", "runs": 4, "seed": 1, "center_points": 2,
                             "constraints": cons})
    region = region_candidates(2, expand_model("linear", 2), constraints=to_coded(AB, cons))
    centre = d.coded[[t == "centre" for t in d.run_type]]
    assert np.allclose(centre, region.mean(axis=0))
    assert np.all(feasible(d.coded, to_coded(AB, cons)))


def test_feasible_box_centre_keeps_centre_points():
    d, _ = build_design(AB, {"type": "d_optimal", "model": "linear", "runs": 4, "seed": 1, "center_points": 2,
                             "constraints": [_le(15, A=1, B=1)]})
    assert np.allclose(d.coded[[t == "centre" for t in d.run_type]], 0.0)


@pytest.mark.parametrize("request_", [{"type": "ccd", "variant": "ccf"}, {"type": "full_factorial"},
                                      {"type": "fractional_factorial", "p": 1}, {"type": "plackett_burman"}])
def test_classical_design_with_a_run_outside_is_rejected(request_):
    fs = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10), Factor("C", 0, 10)])
    with pytest.raises(DesignError, match="outside the constraints"):
        build_design(fs, {**request_, "constraints": [_le(15, A=1, B=1)]})


def test_classical_design_inside_a_loose_constraint_is_kept():
    d, _ = build_design(AB, {"type": "ccd", "variant": "ccf", "constraints": [_le(20, A=1, B=1)]})
    assert d.n_runs == 4 + 4 + 3


def test_candidate_designs_skip_classical_designs_with_the_reason():
    fs = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10), Factor("C", 0, 10)])
    res = candidate_designs(fs, "rsm", {"constraints": [_le(15, A=1, B=1)]})
    assert [c["key"] for c in res["candidates"]] == ["d_optimal"]
    reasons = {s["key"]: s["reason"] for s in res["skipped"]}
    assert set(reasons) == {"ccf", "ccc", "bbd"}
    assert all("outside the constraints" in r for r in reasons.values())
    loose = candidate_designs(fs, "rsm", {"constraints": [_le(30, A=1, B=1)]})
    assert {c["key"] for c in loose["candidates"]} >= {"ccf", "bbd", "d_optimal"}
    with pytest.raises(ConstraintError):
        candidate_designs(fs, "rsm", {"constraints": [_le(15, Z=1)]})


ABD = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10), Factor("D", 0, 10)])


def test_cut_region_refines_the_grid_until_the_model_is_estimable():
    """A + B <= 8 on [0, 10]^3 (QA cycle 1, defect 1): coded a + b <= -0.4. The 2-level grid keeps
    (-1, -1) and the cuts give (0.6, -1), (-1, 0.6): three (a, b) points, too few for A*B. The
    3-level grid keeps (-1,-1), (-1,0), (0,-1) and its cuts add (0.6,-1), (-0.4,0), (-1,0.6),
    (0,-0.4): 7 (a, b) points x 3 levels of D = 21 candidates."""
    cons = to_coded(ABD, [_le(8, A=1, B=1)])
    terms = expand_model("interaction", 3)
    cand = region_candidates(3, terms, 2, (), None, cons)
    assert cand.shape[0] == 21
    assert set(np.unique(cand[:, 2])) == {-1.0, 0.0, 1.0}
    assert {tuple(np.round(r, 12)) for r in cand[:, :2]} == {
        (-1, -1), (-1, 0), (0, -1), (0.6, -1), (-0.4, 0), (-1, 0.6), (0, -0.4)}
    d, diag = build_design(ABD, {"type": "d_optimal", "model": "interaction", "runs": 10, "levels": 2, "seed": 3,
                                 "constraints": [_le(8, A=1, B=1)]})
    assert not diag["singular"] and np.all(feasible(d.coded, cons))
    res = candidate_designs(ABD, "characterization", {"constraints": [_le(8, A=1, B=1)]})
    assert [c["key"] for c in res["candidates"]] == ["d_optimal"]


def test_a_region_that_supports_the_model_keeps_its_candidate_set():
    """Quadratic on the same cut: the 3-level grid already supports it, so no refinement (the
    candidate set is the feasible grid plus its cuts, as before)."""
    cons = to_coded(ABD, [_le(8, A=1, B=1)])
    terms = expand_model("quadratic", 3)
    grid = candidate_grid(3, terms)
    want = np.vstack([grid[feasible(grid, cons)], boundary_points(grid, cons)])
    assert np.array_equal(region_candidates(3, terms, None, (), None, cons), want)


def test_a_region_that_cannot_estimate_the_model_says_so():
    """A <= 0 on [0, 10] leaves only A = 0: no grid can estimate the A effect."""
    from doe_gui.texts import error_message

    with pytest.raises(SingularDesignError, match="constrained region cannot support this model") as e:
        build_design(AB, {"type": "d_optimal", "model": "linear", "runs": 6, "constraints": [_le(0, A=1)]})
    assert error_message(e.value).startswith("Kısıtlı bölge bu modeli desteklemiyor")


# --- optimiser ------------------------------------------------------------------

Q = np.array([[1.0, -0.25], [-0.25, 2.0]])
X_STAR = np.array([0.3, -0.4])


class Concave:
    """y = 10 - (x - x*)' Q (x - x*), maximum 10 at x* (coded)."""
    def predict(self, x):
        d = np.atleast_2d(x) - X_STAR
        return 10.0 - np.einsum("ij,jk,ik->i", d, Q, d)


def _kkt(a, b):
    """Analytic maximiser of the concave quadratic on a . x <= b when x* is outside."""
    qa = np.linalg.solve(Q, a)
    return X_STAR + qa * (b - a @ X_STAR) / (a @ qa)


@pytest.mark.parametrize("a, b", [([1.0, -1.0], 0.2), ([1.0, 1.0], -0.6), ([0.0, -1.0], 0.0)])
@pytest.mark.parametrize("scheme", ["distance", "derringer"])
def test_optimum_is_the_analytic_boundary_optimum(a, b, scheme):
    a = np.array(a)
    assert a @ X_STAR > b  # the unconstrained optimum is infeasible
    goal = Goal("Y", "maximize", low=0, target=100)
    starts = np.array(list(product([-1.0, 0.0, 1.0], repeat=2)))
    res = optimize({"Y": Concave()}, [goal], 2, starts=starts, scheme=scheme, constraints=[(a, b)])
    x = np.array(res["x_coded"])
    expected = _kkt(a, b)
    assert np.all(np.abs(expected) <= 1)
    assert np.max(np.abs(x - expected)) < 1e-4
    assert a @ x <= b + 1e-9
    for s in res["starts"]:
        assert a @ np.array(s["x"]) <= b + 1e-9
        assert a @ np.array(s["start"]) <= b + 1e-9


def test_unconstrained_results_are_unchanged_by_an_inactive_constraint():
    goal = Goal("Y", "maximize", low=0, target=100)
    free = optimize({"Y": Concave()}, [goal], 2)
    loose = optimize({"Y": Concave()}, [goal], 2, constraints=[(np.array([1.0, 1.0]), 5.0)])
    assert np.allclose(free["x_coded"], X_STAR, atol=1e-4)
    assert np.allclose(loose["x_coded"], X_STAR, atol=1e-4)


def test_fixed_factor_is_substituted_into_the_constraint():
    """A - B <= 0.5 (coded) with A fixed at 0.5 leaves B >= 0. With A = 0.5 the best B is
    -0.4 - Q12 (0.5 - 0.3) / Q22 = -0.375 < 0, so the constrained optimum is B = 0."""
    goal = Goal("Y", "maximize", low=0, target=100)
    res = optimize({"Y": Concave()}, [goal], 2, fixed={0: 0.5}, constraints=[(np.array([1.0, -1.0]), 0.5)])
    assert res["x_coded"][0] == 0.5
    assert res["x_coded"][1] == pytest.approx(0.0, abs=1e-6)


def test_no_feasible_setting_is_a_goal_error():
    goal = Goal("Y", "maximize", low=0, target=100)
    with pytest.raises(GoalError, match="no feasible"):
        optimize({"Y": Concave()}, [goal], 2, lower=[-1, -1], upper=[-0.5, -0.5],
                 constraints=[(np.array([-1.0, -1.0]), -1.5)])   # A + B >= 1.5 outside the box


def test_interior_point_and_retraction_are_feasible():
    A, b = matrices([(np.array([1.0, 1.0]), -1.5)], 2)   # a thin corner of the box
    lo, hi = np.full(2, -1.0), np.full(2, 1.0)
    c = interior_point(A, b, lo, hi)
    assert c is not None and (A @ c)[0] < b[0]
    r = retraction(c, A, b, lo, hi)
    rng = np.random.default_rng(0)
    for z in rng.uniform(-1, 1, (200, 2)):
        x = r(z)
        assert A[0] @ x <= b[0] + 1e-12 and np.all(np.abs(x) <= 1)
        if A[0] @ z <= b[0]:
            assert np.allclose(x, z)


# --- Monte Carlo ------------------------------------------------------------------

class Flat:
    s_residual, df_residual = float("nan"), 0

    def predict(self, x):
        return np.zeros(np.atleast_2d(x).shape[0])


def test_mc_samples_outside_the_constraints_count_as_failures():
    """Set point on A + B = 10 with A uniform on [set - 2, set + 2] and B fixed: a sample is
    outside exactly when A > set point. The share equals the count in the same MT19937 stream."""
    cons = to_coded(AB, [_le(10, A=1, B=1)])
    n, seed = 5000, 11
    res = probability_of_failure({"Y": Flat()}, {"Y": {"low": -1, "high": 1}}, AB, [6.0, 4.0],
                                 {"A": {"type": "uniform", "half_width": 2}}, n=n, seed=seed, constraints=cons)
    a = np.random.Generator(np.random.MT19937(seed)).uniform(4.0, 8.0, n)
    expected = float(np.mean(a + 4.0 > 10 + 1e-9 * 11))
    assert res["outside_constraints"] == pytest.approx(expected, abs=1.0 / n)
    assert res["probability_of_failure"] == res["outside_constraints"]  # the model never fails
    assert abs(expected - 0.5) < 0.05
    plain = probability_of_failure({"Y": Flat()}, {"Y": {"low": -1, "high": 1}}, AB, [6.0, 4.0],
                                   {"A": {"type": "uniform", "half_width": 2}}, n=n, seed=seed)
    assert plain["probability_of_failure"] == 0.0 and "outside_constraints" not in plain


# --- CLI ------------------------------------------------------------------------

def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


FACTORS = [{"name": "A", "low": 0, "high": 10}, {"name": "B", "low": 0, "high": 10}]


def test_cli_design_and_designs_honour_constraints(tmp_path, capsys):
    cons = [_le(12, A=1, B=1)]
    cfg = _write(tmp_path / "d.json", {"factors": FACTORS, "design": {"type": "d_optimal", "runs": 8, "seed": 2,
                                                                       "constraints": cons}})
    assert cli.main(["design", "--config", cfg, "--out", str(tmp_path / "d.csv")]) == 0
    import csv
    rows = list(csv.DictReader(open(tmp_path / "d.csv", encoding="utf-8")))
    assert rows and all(float(r["A"]) + float(r["B"]) <= 12 + 1e-9 for r in rows)
    bad = _write(tmp_path / "c.json", {"factors": FACTORS, "design": {"type": "ccd", "constraints": cons}})
    assert cli.main(["design", "--config", bad, "--out", str(tmp_path / "x.csv")]) == 2
    assert "outside the constraints" in capsys.readouterr().err
    cmp_ = _write(tmp_path / "s.json", {"factors": FACTORS, "objective": "rsm", "options": {"constraints": cons}})
    assert cli.main(["designs", "--config", cmp_, "--out", str(tmp_path / "s.json")]) == 0


@pytest.mark.parametrize("cons", [
    {"coefficients": {"A": 1}, "rhs": 5},
    [{"coefficients": {"A": "x"}, "rhs": 5}],
    [{"coefficients": {"Nope": 1}, "rhs": 5}],
    [{"coefficients": {"A": 1}, "type": "=", "rhs": 5}],
])
def test_cli_malformed_constraints_exit_2(tmp_path, capsys, cons):
    for cmd, cfg in (("design", {"factors": FACTORS, "design": {"type": "d_optimal", "runs": 6, "constraints": cons}}),
                     ("designs", {"factors": FACTORS, "objective": "rsm", "options": {"constraints": cons}})):
        path = _write(tmp_path / f"{cmd}.json", cfg)
        assert cli.main([cmd, "--config", path, "--out", str(tmp_path / "o.out")]) == 2
        assert "constraint" in capsys.readouterr().err


def _fitted(tmp_path):
    """Fit y = 10 - (a - 0.3)^2 - 2 (b + 0.4)^2 + 0.5 (a - 0.3)(b + 0.4) exactly (coded) from a CCF."""
    d, _ = build_design(AB, {"type": "ccd", "variant": "ccf", "center_points": 1, "randomize": False})
    nat = AB.to_natural(d.coded)
    y = Concave().predict(d.coded)
    with open(tmp_path / "data.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("A,B,Y\n" + "".join(f"{float(r[0])!r},{float(r[1])!r},{float(v)!r}\n" for r, v in zip(nat, y)))
    fit = _write(tmp_path / "fit.json", {"factors": FACTORS, "responses": ["Y"], "model": "quadratic"})
    assert cli.main(["fit", "--config", fit, "--data", str(tmp_path / "data.csv"),
                     "--out", str(tmp_path / "model.json")]) == 0
    return str(tmp_path / "model.json")


def test_cli_optimize_returns_the_analytic_constrained_optimum(tmp_path, capsys):
    model = _fitted(tmp_path)
    # coded A - B <= 0.2  <=>  (A - 5)/5 - (B - 5)/5 <= 0.2  <=>  A - B <= 1 (natural)
    cons = [_le(1, A=1, B=-1)]
    cfg = _write(tmp_path / "o.json", {"goals": {"Y": {"goal": "maximize", "low": 0, "target": 100}},
                                       "constraints": cons,
                                       "monte_carlo": {"n": 2000, "seed": 3, "residual_noise": False,
                                                       "distributions": {"A": {"type": "uniform", "half_width": 1}}}})
    assert cli.main(["optimize", "--model", model, "--config", cfg, "--out", str(tmp_path / "r.json")]) == 0
    res = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    expected = AB.to_natural(_kkt(np.array([1.0, -1.0]), 0.2))[0]
    got = [res["x_natural"]["A"], res["x_natural"]["B"]]
    assert np.max(np.abs(np.array(got) - expected)) < 1e-3
    assert res["constraints"][0]["value"] == pytest.approx(1.0, abs=1e-6)
    assert res["constraints"][0]["value"] <= 1.0 + 1e-9
    assert all(s["x_natural"]["A"] - s["x_natural"]["B"] <= 1 + 1e-9 for s in res["starts"])
    assert 0.3 < res["monte_carlo"]["outside_constraints"] < 0.7   # a boundary set point
    bad = _write(tmp_path / "b.json", {"goals": {"Y": {"goal": "maximize", "low": 0, "target": 100}},
                                       "constraints": [_le(1, Q=1)]})
    assert cli.main(["optimize", "--model", model, "--config", bad, "--out", str(tmp_path / "r2.json")]) == 2


# --- equality constraints: rejected with their reason (doe.constraints docstring) -------------

def test_equality_constraint_is_rejected_with_its_reason():
    for op in ("=", "=="):
        with pytest.raises(ConstraintError, match=r"constraint 1: equality constraints \('='\) are not supported"):
            validate(AB, [{"coefficients": {"A": 1, "B": 1}, "type": op, "rhs": 10}])


def test_an_equality_region_cannot_support_a_model():
    """The reason, as a known result: A + B = 10 written as A + B <= 10 and A + B >= 10 leaves
    the segment a + b = 0 (coded), where the columns 1, a, b of a linear model satisfy
    a + b = 0 * 1: rank 2 < 3 for every design, so no grid refinement helps."""
    seg = [_le(10, A=1, B=1), {"coefficients": {"A": 1, "B": 1}, "type": ">=", "rhs": 10}]
    cand = region_candidates(2, expand_model("linear", 2), constraints=to_coded(AB, seg))
    assert cand.shape[0] > 2 and np.allclose(cand.sum(axis=1), 0.0)
    assert np.linalg.matrix_rank(np.column_stack([np.ones(len(cand)), cand])) == 2
    with pytest.raises(SingularDesignError, match="constrained region cannot support this model"):
        build_design(AB, {"type": "d_optimal", "model": "linear", "runs": 6, "constraints": seg})


def test_cli_equality_constraint_exits_2_with_the_reason(tmp_path, capsys):
    cfg = _write(tmp_path / "d.json", {"factors": FACTORS, "design": {
        "type": "d_optimal", "runs": 6, "constraints": [{"coefficients": {"A": 1}, "type": "=", "rhs": 5}]}})
    assert cli.main(["design", "--config", cfg, "--out", str(tmp_path / "o.csv")]) == 2
    assert "equality constraints ('=') are not supported" in capsys.readouterr().err


def test_equality_error_is_turkish_in_the_gui():
    from doe_gui.texts import error_message

    with pytest.raises(ConstraintError) as e:
        validate(AB, [{"coefficients": {"A": 1}, "type": "=", "rhs": 5}])
    assert error_message(e.value).startswith("Eşitlik kısıtı (=) desteklenmiyor: deney bölgesini hacimsiz")


def test_violation_is_positive_exactly_where_feasible_fails():
    """``violation`` (the GUI's plot shading) and ``feasible`` agree point by point, including
    points on a boundary and within TOL of it; without constraints it is -inf."""
    from doe.constraints import TOL, violation

    cons = to_coded(ABD, [_le(8, A=1, B=1), {"coefficients": {"D": 1, "A": -1}, "type": ">=", "rhs": -2}])
    rng = np.random.Generator(np.random.MT19937(5))
    X = rng.uniform(-1, 1, (4000, 3))
    a, b = cons[0]
    on = X.copy()
    on[:, 0] = (b - on[:, 1:] @ a[1:]) / a[0]          # exactly on the first plane
    near = on.copy()
    near[:, 0] += 0.5 * TOL                             # inside the tolerance
    for P in (X, on, near):
        assert np.array_equal(violation(P, cons) > 0, ~feasible(P, cons))
    # closed form for one constraint: a . x - b - TOL (1 + |b|)
    assert np.allclose(violation(X, [cons[0]]), X @ a - b - TOL * (1 + abs(b)), atol=1e-15)
    assert np.all(violation(X, []) == -np.inf)
