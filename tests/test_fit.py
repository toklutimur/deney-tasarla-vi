import numpy as np
import pytest
from scipy import stats

from doe.design import central_composite, full_factorial
from doe.fit import (
    FitError,
    anova,
    backward_eliminate,
    cv_groups,
    fit_mlr,
    fit_pls,
    fit_response,
    model_validity,
    nipals,
    reproducibility,
    select_components,
    vip,
)
from doe.terms import expand_model, model_matrix, term_name

NAMES = ["A", "B", "C"]


def ccd3(centre=3):
    return central_composite(3).add_centre_points(centre).coded


def test_model_validity_constants():
    assert model_validity(0.05) == pytest.approx(0.25, abs=1e-4)
    assert model_validity(1.0) == 1.0
    assert model_validity(1e-9) == -0.2
    assert np.isnan(model_validity(float("nan")))


def test_reproducibility_formula():
    assert reproducibility(1.0, 4.0) == 0.75
    assert reproducibility(10.0, 1.0) == -0.2
    assert np.isnan(reproducibility(1.0, 0.0))


def test_exact_linear_dataset():
    d = full_factorial(2, 2).add_centre_points(2).coded
    y = 2 + 3 * d[:, 0] - d[:, 1]
    m = fit_response(d, y, expand_model("linear", 2), ["A", "B"])
    assert m.summary["R2"] == pytest.approx(1.0, abs=1e-12)
    assert m.summary["Q2"] == pytest.approx(1.0, abs=1e-12)
    assert m.coef == pytest.approx([2, 3, -1])
    mk = fit_response(d, y, expand_model("linear", 2), ["A", "B"], cv="kfold")
    assert mk.summary["Q2"] == pytest.approx(1.0, abs=1e-12)


def test_anova_lack_of_fit_hand_example():
    x = np.array([[-1.0], [-1], [0], [0], [1], [1]])
    y = np.array([1.0, 3, 4, 6, 1, 3])
    m = fit_response(x, y, expand_model("linear", 1), ["A"])
    a = m.anova
    assert a["residual"]["SS"] == pytest.approx(18.0)
    assert a["pure_error"]["SS"] == pytest.approx(6.0) and a["pure_error"]["df"] == 3
    assert a["lack_of_fit"]["SS"] == pytest.approx(12.0) and a["lack_of_fit"]["df"] == 1
    assert a["lack_of_fit"]["F"] == pytest.approx(6.0)
    p = stats.f.sf(6.0, 1, 3)
    assert a["lack_of_fit"]["p"] == pytest.approx(p)
    assert m.summary["model_validity"] == pytest.approx(1 + 0.57647 * np.log10(p))
    assert m.summary["reproducibility"] == pytest.approx(1 - 2.0 / (18 / 5))
    assert m.summary["R2"] == pytest.approx(0.0, abs=1e-12)


def test_loo_press_matches_hat_identity():
    d = ccd3()
    rng = np.random.default_rng(1)
    y = 1 + d @ [1, 2, 3] + 0.5 * d[:, 0] ** 2 + rng.normal(0, 0.3, len(d))
    terms = expand_model("quadratic", 3)
    m = fit_response(d, y, terms, NAMES, cv="loo")
    X = model_matrix(d, terms)
    r = fit_mlr(X, y)
    e = y - X @ r.coef
    press_hat = np.sum((e / (1 - r.leverage)) ** 2)
    assert m.summary["PRESS"] == pytest.approx(press_hat, rel=1e-9)
    assert m.summary["Q2"] == pytest.approx(1 - press_hat / np.sum((y - y.mean()) ** 2), rel=1e-9)


def test_mlr_equals_pls_full_components():
    d = ccd3()
    rng = np.random.default_rng(7)
    y = rng.normal(size=len(d)) + d[:, 1] * 2
    terms = expand_model("quadratic", 3)
    X = model_matrix(d, terms)
    b_mlr = fit_mlr(X, y).coef
    b_pls = fit_pls(X, y, X.shape[1] - 1).coef[:, 0]
    assert np.max(np.abs(b_mlr - b_pls)) < 1e-8
    m = fit_response(d, y, terms, NAMES, method="pls", n_components=9)
    assert np.max(np.abs(m.coef - b_mlr)) < 1e-8


def test_coefficient_ci_orthogonal_design():
    d = full_factorial(2, 2).replicate(2).coded
    y = np.array([1.0, 2, 3, 4, 1.2, 2.1, 2.8, 4.3])
    m = fit_response(d, y, expand_model("linear", 2), ["A", "B"])
    s = m.summary["s_residual"]
    c = m.coefficients[1]
    assert c["se"] == pytest.approx(s / np.sqrt(8))
    half = stats.t.ppf(0.975, 5) * s / np.sqrt(8)
    assert c["ci_high"] - c["coef"] == pytest.approx(half)
    assert c["coef"] == pytest.approx(np.mean(y * d[:, 0]))


def test_cv_groups_keep_replicates_together():
    d = full_factorial(2, 3).add_centre_points(4).coded  # 4 identical centre rows
    g = cv_groups(d, "kfold", 7)
    assert len(np.unique(g)) == 7
    centre = np.all(d == 0, axis=1)
    assert len(np.unique(g[centre])) == 1
    assert np.array_equal(cv_groups(d, "loo"), np.arange(len(d)))


def test_nipals_single_y_one_pass_and_multi_y_converges():
    rng = np.random.default_rng(3)
    X = rng.normal(size=(20, 4))
    X -= X.mean(0)
    y = X @ [1, -1, 0.5, 0] + rng.normal(0, 0.1, 20)
    *_, iters = nipals(X, (y - y.mean())[:, None], 2)
    assert iters == [1, 1]
    Y = np.column_stack([y, X @ [0, 1, 1, 1] + rng.normal(0, 0.1, 20)])
    Y -= Y.mean(0)
    W, P, C, T, U, iters = nipals(X, Y, 2)
    assert all(1 < i < 500 for i in iters)
    assert abs(T[:, 0] @ T[:, 1]) < 1e-8 * np.linalg.norm(T[:, 0]) * np.linalg.norm(T[:, 1])  # orthogonal scores
    assert np.allclose(np.linalg.norm(W, axis=0), 1)


def test_vip_sum_of_squares_equals_k():
    d = ccd3()
    rng = np.random.default_rng(4)
    y = d[:, 0] * 3 + rng.normal(0, 0.2, len(d))
    X = model_matrix(d, expand_model("interaction", 3))
    res = fit_pls(X, y, 2)
    v = vip(res)
    assert np.sum(v**2) == pytest.approx(6.0)
    assert np.argmax(v) == 0  # A dominates


def test_component_selection_picks_signal():
    d = ccd3()
    rng = np.random.default_rng(5)
    y = 4 * d[:, 0] + 2 * d[:, 1] + rng.normal(0, 0.05, len(d))
    X = model_matrix(d, expand_model("linear", 3))
    sel = select_components(X, y, cv_groups(d, "kfold"))
    # Orthogonal design, equal column variances: X'X has one eigenvalue, so
    # PLS1 reaches the MLR solution with a single component and stops there.
    assert sel["n_components"] == 1
    assert sel["history"][0]["significant"]
    m = fit_response(d, y, expand_model("linear", 3), NAMES, method="pls", cv="kfold")
    assert m.n_components == 1
    assert np.max(np.abs(m.coef - fit_mlr(X, y).coef)) < 1e-10
    assert m.summary["Q2"] > 0.9
    assert m.vip is not None and set(m.vip) == {"A", "B", "C"}


def test_component_selection_rejects_noise():
    d = ccd3()
    rng = np.random.default_rng(6)
    y = rng.normal(size=len(d))
    X = model_matrix(d, expand_model("quadratic", 3))
    sel = select_components(X, y, cv_groups(d, "kfold"))
    assert sel["n_components"] == 1  # minimum 1 even when nothing is significant
    assert not sel["history"][0]["significant"]


def test_multi_response_needed_rule():
    from doe.fit.model import _needed
    assert [_needed(m) for m in (1, 2, 4, 9, 24, 25, 50)] == [1, 1, 2, 3, 5, 5, 10]


def test_backward_elimination_respects_hierarchy():
    d = ccd3(4)
    rng = np.random.default_rng(11)
    y = 5 + 2 * d[:, 0] - 1.5 * d[:, 1] + 1.0 * d[:, 0] ** 2 + rng.normal(0, 0.1, len(d))
    terms = expand_model("quadratic", 3)
    full = fit_response(d, y, terms, NAMES)
    model, hist = backward_eliminate(d, y, terms, NAMES)
    names = model.term_names
    assert {"A", "B", "A^2"} <= set(names)
    assert model.summary["Q2"] >= full.summary["Q2"]
    assert len(hist) > 1
    # hierarchy: every remaining higher term keeps its parents
    for t in model.terms:
        for i in set(t):
            if len(t) > 1:
                assert (i,) in model.terms


def test_backward_elimination_keeps_parents_without_main_effects():
    # True model has A*B and C^2 but no main effects: dropping A, B or C
    # would raise Q2, so only hierarchy keeps them.
    d = ccd3(4)
    rng = np.random.default_rng(12)
    y = 5 + 3 * d[:, 0] * d[:, 1] + 2 * d[:, 2] ** 2 + rng.normal(0, 0.1, len(d))
    terms = expand_model("quadratic", 3)
    model, hist = backward_eliminate(d, y, terms, NAMES)
    names = set(model.term_names)
    assert {"A*B", "C^2"} <= names
    assert {"A", "B", "C"} <= names
    removed = {h["removed"] for h in hist[1:]}
    assert removed and removed.isdisjoint({"A", "B", "C"})


def test_pls_rejects_model_without_constant():
    d = full_factorial(3, 2).coded
    y = 3 * d[:, 0] - 2 * d[:, 1]
    terms = expand_model(["-1", "A", "B"], 2, ["A", "B"])
    assert terms == [(0,), (1,)]
    m = fit_response(d, y, terms, ["A", "B"])
    assert m.coef == pytest.approx([3.0, -2.0])
    with pytest.raises(FitError, match="constant"):
        fit_response(d, y, terms, ["A", "B"], method="pls", n_components=1)
    with pytest.raises(FitError, match="constant"):
        fit_pls(model_matrix(d, terms), y, 1)
    # an explicit constant written last is moved to the front
    assert expand_model(["A", "1"], 2, ["A", "B"]) == [(), (0,)]


def test_missing_response_rows_dropped_and_bad_method():
    d = full_factorial(2, 2).add_centre_points(2).coded
    y = np.array([1.0, 2, 3, 4, np.nan, 2.5])
    m = fit_response(d, y, expand_model("linear", 2), ["A", "B"])
    assert m.summary["n"] == 5 and m.summary["n_missing"] == 1
    with pytest.raises(FitError):
        fit_response(d, y, expand_model("linear", 2), ["A", "B"], method="xyz")


def test_anova_regression_f():
    d = full_factorial(2, 2).replicate(2).coded
    y = np.array([1.0, 2, 3, 4, 1.2, 2.1, 2.8, 4.3])
    X = model_matrix(d, expand_model("linear", 2))
    b = fit_mlr(X, y).coef
    tab = anova(y, X @ b, 3, d)
    ss_reg = np.sum((X @ b - y.mean()) ** 2)
    assert tab["regression"]["SS"] == pytest.approx(ss_reg)
    F = (ss_reg / 2) / (tab["residual"]["SS"] / 5)
    assert tab["regression"]["F"] == pytest.approx(F)
    assert tab["regression"]["p"] == pytest.approx(stats.f.sf(F, 2, 5))
    assert term_name((0, 0), ["A"]) == "A^2"


def test_r2adj_hand_value():
    d = full_factorial(2, 2).replicate(2).coded
    y = np.array([1.0, 2, 3, 4, 1.2, 2.1, 2.8, 4.3])
    m = fit_response(d, y, expand_model("linear", 2), ["A", "B"])
    X = model_matrix(d, expand_model("linear", 2))
    e = y - X @ np.linalg.lstsq(X, y, rcond=None)[0]
    ss_res, ss_tot = e @ e, np.sum((y - y.mean()) ** 2)
    assert m.summary["R2adj"] == pytest.approx(1 - (ss_res / 5) / (ss_tot / 7))
    assert m.summary["R2adj"] < m.summary["R2"]


# --- QA4: Q2 with a run of leverage 1 --------------------------------------------------------

def _loo_q2_closed_form(X, y):
    """Q2 = 1 - sum((e_i / (1 - h_ii))^2) / SS_totc (Allen's PRESS, Cook & Weisberg 1982)."""
    H = X @ np.linalg.pinv(X)
    e = y - H @ y
    h = np.diag(H)
    return 1 - np.sum((e / (1 - h)) ** 2) / np.sum((y - y.mean()) ** 2)


def test_q2_is_invariant_to_an_affine_recoding_and_matches_allen_press():
    x = np.array([-1.0, -0.5, 0.0, 0.5, 1.0, 0.0, 0.75])
    y = np.array([3.1, 1.9, 1.2, 1.4, 2.6, 0.9, 2.2])
    terms = expand_model("quadratic", 1)
    q2 = [fit_response(c[:, None], y, terms, ["A"], cv="loo").summary["Q2"] for c in (x, 0.5 * x + 0.5, 3 * x - 2)]
    assert q2[0] == pytest.approx(_loo_q2_closed_form(model_matrix(x[:, None], terms), y), rel=1e-12)
    assert q2[1] == pytest.approx(q2[0], rel=1e-12) and q2[2] == pytest.approx(q2[0], rel=1e-12)


@pytest.mark.parametrize("cv", ["loo"])
def test_q2_is_undefined_when_a_left_out_run_has_leverage_one(cv):
    """x = (-1, -1, -1, 1) with a linear model: the single run at x = 1 has h = 1, so its PRESS
    residual is 0/0. A refit without it predicts it by the minimum-norm solution: 0 in the
    coding (-1, 1) and mean(y) in the coding (0, 1), two different Q2 for one model. Both
    codings must report Q2 undefined (NaN), and the model itself is unchanged."""
    x = np.array([-1.0, -1.0, -1.0, 1.0])
    y = np.array([1.0, 2.0, 3.0, 7.0])
    terms = expand_model("linear", 1)
    models = [fit_response(c[:, None], y, terms, ["A"], cv=cv) for c in (x, 0.5 * x + 0.5)]
    assert fit_mlr(model_matrix(x[:, None], terms), y).leverage[3] == pytest.approx(1.0)
    for m in models:
        assert np.isnan(m.summary["Q2"]) and np.isnan(m.summary["PRESS"])
        assert m.summary["R2"] == pytest.approx(1 - 2.0 / np.sum((y - y.mean()) ** 2))
    assert models[0].predict(np.array([[1.0]]))[0] == pytest.approx(7.0)


def test_estimable_rows_of_a_rank_deficient_fit():
    X = np.array([[1.0, -1.0], [1.0, -1.0]])
    res = fit_mlr(X, np.array([1.0, 2.0]))
    assert res.estimable(np.array([[2.0, -2.0], [1.0, 1.0]])).tolist() == [True, False]


# QA4 review C1: k-fold Q2 is main's minimum-norm refit (values recorded on main 6381004); only
# leave-one-out with a run of leverage 1 is undefined
_MAIN_Q2 = {
    ("q2", "characterization", "full_fac", 0): (-0.3426940323905594, -0.32902652651865205),
    ("q2", "characterization", "full_fac", 2): (None, -0.1062264092430607),
    ("q3", "rsm", "bbd", 0): (-1.7896298513229971, -3.8697089524480717),
    ("q3", "rsm", "bbd", 2): (None, -0.8372616512991968),
    ("q4", "rsm", "ccc", 0): (0.07552818372824299, -0.26787655282861955),
    ("q4", "rsm", "ccc", 2): (-0.045380777650700255, -0.5108088378788249),
    ("q5", "screening", "frac_fac", 0): (0.48274733227437183, 0.44151834654157873),
    ("q5", "screening", "frac_fac", 2): (0.3620323555144612, 0.32604785132297076),
    ("q6", "screening", "pb", 0): (-1.083155011229993, -2.997843985665138),
    ("q6", "screening", "pb", 2): (None, -5.4180814695957125),   # main: -5.316 (min-norm)
}


def _standard_design(k, objective, key):
    from doe.design import build_design
    from doe.design.select import DEFAULT_MODEL, _requests, _table, normalise_options
    from doe.factors import FactorSet

    fs = FactorSet.from_dicts([{"name": chr(65 + i), "low": 0, "high": 10} for i in range(k)])
    model = DEFAULT_MODEL[objective]
    for kk, _label, req, _reason in _requests(fs, objective, model, normalise_options(None), _table()):
        if kk == key and req is not None:
            return fs, build_design(fs, req)[0].coded, expand_model(model, k, fs.names, fs.qual)
    raise AssertionError(key)


@pytest.mark.parametrize("case", sorted(_MAIN_Q2))
def test_q2_of_standard_designs_equals_main(case):
    tag, objective, key, miss = case
    fs, c, terms = _standard_design(int(tag[1]), objective, key)
    rng = np.random.default_rng(1)
    y = rng.normal(size=len(c)) + c[:, 0]
    y[:miss] = np.nan
    loo, kfold = _MAIN_Q2[case]
    got = {cv: fit_response(c, y, terms, fs.names, "y", "mlr", None, cv, 7).summary["Q2"] for cv in ("loo", "kfold")}
    assert got["kfold"] == pytest.approx(kfold, rel=1e-9)
    if loo is None:   # two runs missing leave a run of leverage 1: LOO Q2 undefined (our choice)
        assert np.isnan(got["loo"])
    else:
        assert got["loo"] == pytest.approx(loo, rel=1e-9)
