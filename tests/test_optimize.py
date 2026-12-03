import numpy as np
import pytest
from scipy import stats

from doe.design import central_composite
from doe.factors import Factor, FactorSet
from doe.fit import fit_response
from doe.fit.model import ResponseModel
from doe.optimize import Goal, GoalError, nelder_mead, optimize, probability_of_failure, total_desirability
from doe.terms import expand_model

X_STAR = np.array([0.3, -0.4])


def concave(x):
    a, b = x
    return 10 - (a - 0.3) ** 2 - 2 * (b + 0.4) ** 2 + 0.5 * (a - 0.3) * (b + 0.4)


def quad_model():
    d = central_composite(2).add_centre_points(3).coded
    y = np.array([concave(r) for r in d])
    return fit_response(d, y, expand_model("quadratic", 2), ["A", "B"], response="Y")


# --- Nelder-Mead ------------------------------------------------------------

def test_nelder_mead_finds_concave_maximum():
    r = nelder_mead(lambda x: -concave(x), [0.9, 0.9], [-1, -1], [1, 1])
    assert np.max(np.abs(r.x - X_STAR)) < 1e-3
    assert r.converged and 31 <= r.n_evals <= 5000


def test_nelder_mead_rosenbrock_and_eval_cap():
    rosen = lambda x: (1 - x[0]) ** 2 + 100 * (x[1] - x[0] ** 2) ** 2
    r = nelder_mead(rosen, [-1.2, 1.0], start_range=0.5)
    assert np.allclose(r.x, [1, 1], atol=1e-3)
    capped = nelder_mead(rosen, [-1.2, 1.0], max_evals=40)
    assert not capped.converged and capped.n_evals <= 40 + 3


def test_nelder_mead_minimum_evaluations():
    r = nelder_mead(lambda x: 0.0, [0.0, 0.0])  # flat: converged at once, but >= 31 evals
    assert r.n_evals >= 31


def test_bounds_clip_and_penalty():
    f = lambda x: (x[0] - 3.0) ** 2  # unconstrained optimum outside the box
    for mode in ("clip", "penalty"):
        r = nelder_mead(f, [0.0], [-1], [1], bounds=mode)
        assert r.x[0] == pytest.approx(1.0, abs=1e-3)


# --- desirability ---------------------------------------------------------

def test_distance_desirability_scale():
    g = Goal("Y", "maximize", low=10, target=20)
    assert g.score(20) == 0.0 and g.score(30) == 0.0
    assert g.score(10) == pytest.approx(-100.0)
    assert g.score(15) == pytest.approx(100 * ((1 - 0.25) - 1))
    assert g.score(5) == pytest.approx(-150.0)        # linear tail beyond the limit
    gc = Goal("Y", "maximize", low=10, target=20, critical=True)
    assert gc.score(5) == pytest.approx(100 * (-5.0 - 1))
    t = Goal("Z", "target", low=0, high=10)
    assert t.target == 5 and t.score(5) == 0.0
    total, per = total_desirability([g, Goal("Z", "minimize", target=0, high=4, weight=3)],
                                    {"Y": 15, "Z": 2})
    assert total == pytest.approx((1 * -25 + 3 * -25) / 4)


def test_derringer_suich_geometric_mean():
    g1 = Goal("A", "maximize", low=0, target=10)
    g2 = Goal("B", "minimize", target=0, high=10, s_low=2)
    total, per = total_desirability([g1, g2], {"A": 5, "B": 5}, scheme="derringer")
    assert per == {"A": 0.5, "B": 0.25}
    assert total == pytest.approx(np.sqrt(0.5 * 0.25))
    assert total_desirability([g1], {"A": -1}, "derringer")[0] == 0.0


def test_goal_validation():
    with pytest.raises(GoalError):
        Goal("Y", "maximize", low=5, target=1)
    with pytest.raises(GoalError):
        Goal("Y", "nope", low=1, target=2)


# --- multi-start optimiser --------------------------------------------------

def test_optimizer_finds_known_maximum_of_fitted_quadratic():
    m = quad_model()
    assert m.summary["R2"] == pytest.approx(1.0)
    d = central_composite(2).coded
    goal = Goal("Y", "maximize", low=0, target=100)  # target above the max: d increases with Y
    res = optimize({"Y": m}, [goal], 2, starts=d)
    assert np.max(np.abs(np.array(res["x_coded"]) - X_STAR)) < 1e-3
    assert res["predicted"]["Y"] == pytest.approx(10.0, abs=1e-6)
    assert len(res["starts"]) == 9  # 8 distinct CCD runs + centre
    assert res["desirability"] == max(s["desirability"] for s in res["starts"])
    ds = optimize({"Y": m}, [goal], 2, starts=d, scheme="derringer")
    assert np.max(np.abs(np.array(ds["x_coded"]) - X_STAR)) < 1e-3


def test_optimizer_target_and_fixed_factor():
    m = quad_model()
    res = optimize({"Y": m}, [Goal("Y", "target", low=8, target=9, high=10)], 2, fixed={1: -0.4})
    assert res["x_coded"][1] == -0.4
    assert res["predicted"]["Y"] == pytest.approx(9.0, abs=1e-4)


# --- Monte Carlo ------------------------------------------------------------

def linear_model(s=float("nan"), df=0):
    m = ResponseModel("Y", ["X"], [(), (0,)], "mlr", np.array([2.0, 3.0]))
    m.summary = {"s_residual": s, "df_residual": df}
    return m


def test_mc_matches_analytic_normal_probability():
    fs = FactorSet([Factor("X", 0, 10)])
    # X ~ N(5, 1) natural -> coded sd 0.2 -> Y = 2 + 3 * coded ~ N(2, 0.6)
    res = probability_of_failure({"Y": linear_model()}, {"Y": {"high": 3.0}}, fs, [5.0],
                                 {"X": {"type": "normal", "sd": 1.0}}, n=20_000, seed=42)
    p = stats.norm.sf(1.0 / 0.6)
    assert abs(res["probability_of_failure"] - p) < 3 * np.sqrt(p * (1 - p) / 20_000)


def test_mc_t_noise_matches_analytic_t_probability():
    fs = FactorSet([Factor("X", 0, 10)])
    res = probability_of_failure({"Y": linear_model(s=0.5, df=4)}, {"Y": {"low": 1.0, "high": 3.0}}, fs,
                                 [5.0], n=20_000, seed=7)
    p = 2 * stats.t.sf(1.0 / 0.5, 4)
    assert abs(res["probability_of_failure"] - p) < 3 * np.sqrt(p * (1 - p) / 20_000)
    again = probability_of_failure({"Y": linear_model(s=0.5, df=4)}, {"Y": {"low": 1.0, "high": 3.0}}, fs,
                                   [5.0], n=20_000, seed=7)
    assert again == res


def test_mc_uniform_triangular_and_fixed():
    fs = FactorSet([Factor("X", 0, 10)])
    u = probability_of_failure({"Y": linear_model()}, {"Y": {"high": 2.0}}, fs, [5.0],
                               {"X": {"type": "uniform", "low": 0, "high": 10}}, n=20_000, seed=1)
    assert abs(u["probability_of_failure"] - 0.5) < 3 * np.sqrt(0.25 / 20_000)
    tri = probability_of_failure({"Y": linear_model()}, {"Y": {"high": 2.0}}, fs, [5.0],
                                 {"X": {"type": "triangular", "low": 0, "high": 10}}, n=20_000, seed=1)
    assert abs(tri["probability_of_failure"] - 0.5) < 3 * np.sqrt(0.25 / 20_000)
    hw = probability_of_failure({"Y": linear_model()}, {"Y": {"high": 2.0}}, fs, [5.0],
                                {"X": {"type": "uniform", "half_width": 5}}, n=20_000, seed=1)
    assert hw == u  # half_width 5 around 5 is the same [0, 10] stream
    fx = probability_of_failure({"Y": linear_model()}, {"Y": {"high": 2.5}}, fs, [5.0], n=100, seed=1)
    assert fx["probability_of_failure"] == 0.0


def test_centre_start_is_centre_of_user_box():
    class Lin:
        def predict(self, x):
            return np.atleast_2d(x)[:, 0]
    res = optimize({"Y": Lin()}, [Goal("Y", "target", low=0.0, target=0.45, high=1.0)], 1,
                   lower=[0.2], upper=[0.6], max_evals=31)
    assert res["starts"][0]["start"] == [pytest.approx(0.4)]


def test_mc_categorical_held_at_level():
    from doe.optimize.montecarlo import MonteCarloError
    fs = FactorSet([Factor("X", 0, 10), Factor("C", kind="categorical", levels=("lo", "hi"))])
    m = ResponseModel("Y", ["X", "C"], [(), (0,), (1,)], "mlr", np.array([2.0, 3.0, 1.0]))
    m.summary = {"s_residual": float("nan"), "df_residual": 0}
    hi = probability_of_failure({"Y": m}, {"Y": {"high": 2.5}}, fs, [5.0, "hi"], n=50, seed=1)
    lo = probability_of_failure({"Y": m}, {"Y": {"high": 2.5}}, fs, [5.0, "lo"], n=50, seed=1)
    assert hi["probability_of_failure"] == 1.0 and lo["probability_of_failure"] == 0.0
    with pytest.raises(MonteCarloError):
        probability_of_failure({"Y": m}, {"Y": {"high": 2.5}}, fs, [5.0, "hi"],
                               {"C": {"type": "uniform", "half_width": 1}}, n=10, seed=1)


def test_weighted_total_with_unequal_scores():
    g1 = Goal("Y", "maximize", low=10, target=20, weight=1)   # y=15 -> -25
    g2 = Goal("Z", "minimize", target=0, high=4, weight=3)     # z=0  -> 0
    total, per = total_desirability([g1, g2], {"Y": 15, "Z": 0})
    assert per == {"Y": pytest.approx(-25.0), "Z": 0.0}
    assert total == pytest.approx(-25.0 / 4)


def test_nelder_mead_expansion_accelerates():
    # On f(x) = x the simplex should keep doubling its step (expansion 2):
    # after 60 evaluations it is far beyond what reflection alone reaches (~ -6).
    r = nelder_mead(lambda x: x[0], [0.0], max_evals=60, start_range=0.2)
    assert r.x[0] < -1e3
