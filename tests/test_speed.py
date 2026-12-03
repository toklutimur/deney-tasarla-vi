"""Speed-ups that must not change results (QA cycle 1, defect 9).

* ``model_matrix`` builds columns from a cached plan: compared bit for bit with the plain
  column-by-column loop (the product definition of a model term).
* ``backward_eliminate`` screens trial PRESS values in closed form and refits only the
  shortlist: compared with the plain greedy loop that refits every trial, on designs with
  exact ties (symmetric CCD, perfect fits), k-fold CV, missing values and a 3-level factor.
  The closed form itself is checked against leave-one-out refits (Cook & Weisberg identity).
* the optimiser predicts only the responses with a goal while it searches.
"""

import json
from itertools import product

import numpy as np
import pytest

import doe.fit.refine as refine_mod
from doe.design import build_design, central_composite, full_factorial
from doe.factors import FactorSet
from doe.fit import backward_eliminate, fit_response
from doe.fit.model import FitError
from doe.fit.validation import cv_groups
from doe.optimize import Goal, optimize
from doe.terms import contrast, expand_model, model_matrix, qual_levels, removable_terms, term_name


def loop_matrix(coded, terms, categorical=()):
    """The definition: column = 1 * x_i * x_j ... (term order), times one contrast column per
    qualitative factor of more than 2 levels (sorted), one column per combination."""
    x = np.atleast_2d(np.asarray(coded, dtype=float))
    ql = qual_levels(categorical)
    cols = []
    for t in terms:
        col = np.ones(x.shape[0])
        for i in t:
            if i not in ql:
                col = col * x[:, i]
        q = sorted(i for i in set(t) if i in ql)
        if not q:
            cols.append(col)
            continue
        for combo in product(*(range(ql[i] - 1) for i in q)):
            c = col.copy()
            for i, cc in zip(q, combo):
                c = c * contrast(x[:, i], ql[i])[:, cc]
            cols.append(c)
    return np.column_stack(cols) if cols else np.empty((x.shape[0], 0))


def bits(a):
    return np.ascontiguousarray(a, dtype=float).view(np.uint64)


@pytest.mark.parametrize("seed", range(40))
def test_model_matrix_bit_identical_to_loop(seed):
    rng = np.random.default_rng(seed)
    k, n = int(rng.integers(1, 7)), int(rng.integers(1, 25))
    cat = {j: tuple(range(int(rng.integers(2, 5)))) for j in range(k) if rng.random() < 0.3}
    x = rng.uniform(-1, 1, (n, k))
    x[0, 0] = -0.0
    for j, lv in cat.items():
        x[:, j] = np.linspace(-1, 1, len(lv))[rng.integers(0, len(lv), n)]
    terms = expand_model(["linear", "interaction", "quadratic"][seed % 3], k, [f"F{i}" for i in range(k)], cat)
    if k >= 2 and 1 not in cat:
        terms = terms + [(0, 1, 1)]          # a cubic term
    if seed % 4 == 0:
        terms = terms[1:]                    # no constant
    got, want = model_matrix(x, terms, cat), loop_matrix(x, terms, cat)
    assert got.shape == want.shape and got.flags.c_contiguous
    assert np.array_equal(bits(got), bits(want))
    coef = rng.normal(size=want.shape[1])
    assert np.array_equal(bits(got @ coef), bits(want @ coef))
    one = x[:1]                              # the optimiser's one-point path
    assert np.array_equal(bits(model_matrix(one, terms, cat) @ coef), bits(loop_matrix(one, terms, cat) @ coef))


def test_model_matrix_rejects_a_factor_index_outside_the_matrix():
    with pytest.raises(ValueError, match="outside"):
        model_matrix(np.zeros((2, 2)), [(), (2,)])


def plain_backward(coded, y, terms, names, method, cv, groups, tol, categorical):
    """The greedy loop of ``doe.fit.refine`` without the screen: refit every trial."""
    terms = list(terms)
    model = fit_response(coded, y, terms, names, "Y", method, None, cv, groups, categorical)
    history = [{"removed": None, "Q2": model.summary["Q2"], "n_terms": len(terms)}]
    while len(terms) > 2:
        q2_now, best = model.summary["Q2"], None
        for t in removable_terms(terms):
            try:
                trial = fit_response(coded, y, [x for x in terms if x != t], names, "Y", method, None, cv, groups,
                                     categorical)
            except (FitError, np.linalg.LinAlgError):
                continue
            q2 = trial.summary["Q2"]
            if not np.isfinite(q2) or q2 < q2_now - tol:
                continue
            if best is None or q2 > best[0]:
                best = (q2, t, trial)
        if best is None:
            break
        q2, t, model = best
        terms = [x for x in terms if x != t]
        history.append({"removed": term_name(t, names), "Q2": q2, "n_terms": len(terms)})
    return model, history


def _case(seed):
    rng = np.random.default_rng(100 + seed)
    k = 3 if seed % 2 else 4
    facs = [{"name": f"F{j}", "low": 0, "high": 1} for j in range(k)]
    if seed % 3 == 0:
        facs[-1] = {"name": f"F{k - 1}", "kind": "categorical", "levels": ["a", "b", "c"]}
    fs = FactorSet.from_dicts(facs)
    terms = expand_model("quadratic", k, fs.names, fs.qual)
    if seed % 3 == 0:
        req = {"type": "d_optimal", "runs": 22, "seed": seed, "starts": 2, "center_points": 2}
    else:
        req = {"type": "ccd", "variant": "ccf", "center_points": 3, "seed": seed}
    X, _ = build_design(fs, req)
    X = X.coded
    mode = seed % 4
    if mode == 0:
        y = rng.normal(size=len(X))
    elif mode == 1:     # exact symmetric function: many trials tie in Q2
        y = 1.0 + X[:, 0] ** 2 + X[:, 1] ** 2
    elif mode == 2:
        y = 2.0 + X[:, 0] - 0.5 * X[:, 1] * X[:, 0] + 0.05 * rng.normal(size=len(X))
    else:
        y = rng.normal(size=len(X))
        y[3] = np.nan
    cv = "kfold" if seed % 5 == 0 else "loo"
    return X, y, terms, fs, cv, [0.0, 0.02][seed % 2]


@pytest.mark.parametrize("seed", range(16))
def test_screened_refinement_equals_the_plain_loop(seed):
    X, y, terms, fs, cv, tol = _case(seed)
    m1, h1 = backward_eliminate(X, y, terms, fs.names, "Y", "mlr", cv, 7, tol, None, fs.qual)
    m2, h2 = plain_backward(X, y, terms, fs.names, "mlr", cv, 7, tol, fs.qual)
    assert h1 == h2
    assert json.dumps(m1.to_dict(), default=str) == json.dumps(m2.to_dict(), default=str)   # NaN-safe


@pytest.mark.parametrize("cv", ["loo", "kfold"])
def test_screened_press_is_the_refit_press(cv):
    coded = full_factorial(3, 3).coded            # 27 distinct points: 7 k-fold groups of 3-4
    rng = np.random.default_rng(5)
    y = rng.normal(size=len(coded))
    terms = expand_model("quadratic", 3)
    groups = cv_groups(coded, cv, 7)
    exact = fit_response(coded, y, terms, ["A", "B", "C"], cv=cv).summary["PRESS"]
    assert refine_mod.screened_press(coded, y, terms, groups) == pytest.approx(exact, rel=1e-10)


def test_screen_steps_aside_when_a_group_holds_the_leverage():
    """k-fold on a CCF puts the 3 centre runs in one group; without them the square terms are
    barely estimable, so the screen returns None and the trial is refitted exactly."""
    coded = central_composite(3, "ccf").add_centre_points(3).coded
    y = np.random.default_rng(2).normal(size=len(coded))
    groups = cv_groups(coded, "kfold", 7)
    assert refine_mod.screened_press(coded, y, expand_model("quadratic", 3), groups) is None


def test_refinement_refits_only_a_shortlist(monkeypatch):
    """Without the screen every round refits every removable term (one LOO refit per run each);
    with it a round with a clear winner refits one or two."""
    rng = np.random.default_rng(1)
    coded = central_composite(4, "ccf").add_centre_points(3).coded
    y = 1 + coded[:, 0] + 0.1 * rng.normal(size=len(coded))
    terms = expand_model("quadratic", 4)
    calls = []
    real = refine_mod.fit_response
    monkeypatch.setattr(refine_mod, "fit_response", lambda *a, **k: calls.append(1) or real(*a, **k))
    _, history = backward_eliminate(coded, y, terms, list("ABCD"), "Y")
    rounds = len(history)
    assert len(calls) <= 1 + 3 * rounds          # plain loop: about 1 + 10 * rounds here
    assert len(history) > 5


def test_optimiser_predicts_only_goal_responses_while_searching():
    class Model:
        def __init__(self, slope):
            self.slope, self.calls = slope, 0

        def predict(self, x):
            self.calls += 1
            return np.atleast_2d(x)[:, 0] * self.slope

    with_goal, without = Model(1.0), Model(-1.0)
    res = optimize({"Y": with_goal, "Z": without}, [Goal("Y", "maximize", low=0.0, target=1.0)], 1)
    assert res["x_coded"][0] == pytest.approx(1.0, abs=1e-6)
    assert without.calls == 1                    # only at the reported optimum
    assert with_goal.calls > 30
    assert set(res["predicted"]) == {"Y", "Z"}
