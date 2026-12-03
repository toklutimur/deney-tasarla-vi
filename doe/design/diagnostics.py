"""Design diagnostics on the coded model matrix X (n runs x p terms).

These are the standard textbook definitions (Atkinson, Donev & Tobias 2007),
"our definition":

* ``log_det``           log det(X'X), from the SVD of X: 2 * sum(log s_i)
* ``d_efficiency``      100 * det(X'X)^(1/p) / n   (100 for an orthogonal +-1 design)
* ``g_efficiency``      100 * p / (n * max_x x'(X'X)^-1 x), max over the region
                        points (candidate set, else a 3-level grid plus the runs)
* ``condition_number``  s_max / s_min of X
* ``avg_pred_variance`` mean over the region points of x'(X'X)^-1 x (I-criterion)

``df_breakdown`` splits the degrees of freedom into model / residual / pure error / lack of
fit (closed form, see its docstring). ``coefficient_power`` gives the t-test power of each
coefficient for an effect of one residual SD (our definition, see its docstring).
"""

from __future__ import annotations

import math

import numpy as np
from scipy import special

from doe.design.base import full_grid, grid_levels
from doe.terms import column_terms, model_matrix

SINGULAR_MIN = 1e-17   # min eigenvalue of X'X (= min singular value of X squared)
SINGULAR_COND = 1e5    # max/min eigenvalue of X'X


class SingularDesignError(ValueError):
    pass


SINGULAR_MESSAGE = (
    "Matrix is singular. The current candidate set might not be rich enough "
    "or the model is too complex for the number of runs."
)


def log_det(X: np.ndarray) -> float:
    s = np.linalg.svd(X, compute_uv=False)
    if X.shape[0] < X.shape[1] or s.min() <= 0:
        return float("-inf")
    return float(2.0 * np.sum(np.log(s)))


def information_ok(X: np.ndarray) -> bool:
    """Singularity guard on the information matrix X'X."""
    if X.shape[0] < X.shape[1]:
        return False
    s = np.linalg.svd(X, compute_uv=False)
    ev_min, ev_max = s.min() ** 2, s.max() ** 2
    return bool(ev_min >= SINGULAR_MIN and ev_max / ev_min <= SINGULAR_COND)


def inverse_information(X: np.ndarray) -> np.ndarray:
    _, s, vt = np.linalg.svd(X, full_matrices=False)
    return (vt.T / s**2) @ vt


def region_points(coded: np.ndarray, levels: int = 3, categorical=()) -> np.ndarray:
    k = coded.shape[1]
    lv = grid_levels(k, levels, categorical)
    grid = full_grid(lv) if math.prod(lv) <= 50_000 else np.empty((0, k))  # exact int (no int64 overflow)
    return np.vstack([grid, coded])


def df_breakdown(coded: np.ndarray, n_terms: int, decimals: int = 9) -> dict:
    """Degrees of freedom of a design for a model with ``n_terms`` coefficients (constant
    included), closed form (Montgomery, Design and Analysis of Experiments, ch. 6 and 11):

    * ``n``            runs
    * ``model``        n_terms - 1 (the constant is not counted)
    * ``residual``     n - n_terms
    * ``pure_error``   sum over distinct factor settings of (replicates - 1), i.e.
                       n - number of distinct settings
    * ``lack_of_fit``  residual - pure_error = distinct settings - n_terms

    Settings are compared after rounding to ``decimals`` places (our choice: coded values from
    different builders differ only by float noise). Negative residual / lack-of-fit values mean
    the model has more terms than the design can estimate; they are reported as they are.
    """
    coded = np.atleast_2d(np.asarray(coded, dtype=float))
    n = int(coded.shape[0])
    distinct = int(np.unique(np.round(coded, decimals) + 0.0, axis=0).shape[0]) if n else 0
    residual = n - int(n_terms)
    pure_error = n - distinct
    return {"n": n, "n_terms": int(n_terms), "model": int(n_terms) - 1, "residual": residual,
            "pure_error": pure_error, "lack_of_fit": residual - pure_error, "distinct": distinct}


def coefficient_power(coded: np.ndarray, terms, alpha: float = 0.05, effect: float = 1.0,
                      categorical=()) -> dict:
    """Power of the two-sided t-test of each model coefficient, our choice of definition: the design is judged for a coefficient of size
    ``effect`` residual standard deviations in coded units (default 1, i.e. coefficient = sigma).

    With c_jj = diag((X'X)^-1)_j and df = n - p (the residual DF of ``df_breakdown``) the test
    statistic b_j / se(b_j) follows a noncentral t with df and noncentrality
    delta_j = effect / sqrt(c_jj), so

        power_j = P(|T| > t_crit) = 1 - F(t_crit; df, delta_j) + F(-t_crit; df, delta_j),
        t_crit = t(1 - alpha/2; df)

    (``scipy.special.nctdtr`` / ``stdtrit``; ``scipy.stats`` stays out of ``doe/``). As the
    effect goes to 0 the power goes to ``alpha``. Returns ``{"df", "power": [per term, NaN when
    it cannot be computed], "min_power": minimum over the non-constant terms (NaN when there
    is none, df <= 0 or X'X is singular)}``. With a qualitative factor of k > 2 levels
    (``categorical``, see ``doe.terms``) ``power`` has one entry per model-matrix column (each
    contrast column), not per term."""
    X = model_matrix(coded, terms, categorical)
    n, p = X.shape
    df = n - p
    nan = float("nan")
    s = np.linalg.svd(X, compute_uv=False) if X.size else np.zeros(0)
    if df <= 0 or p == 0 or s.min() <= 1e-12 * s.max():
        return {"df": int(df), "power": [nan] * p, "min_power": nan}
    c = np.clip(np.diag(inverse_information(X)), 1e-300, None)
    delta = float(effect) / np.sqrt(c)
    t_crit = special.stdtrit(df, 1.0 - alpha / 2.0)
    power = 1.0 - special.nctdtr(df, delta, t_crit) + special.nctdtr(df, delta, -t_crit)
    power = np.clip(power, 0.0, 1.0)
    col_term = column_terms(terms, categorical)
    others = [float(power[j]) for j, ti in enumerate(col_term) if len(terms[ti]) > 0]
    return {"df": int(df), "power": [float(v) for v in power], "min_power": min(others) if others else nan}


def design_diagnostics(coded: np.ndarray, terms, region: np.ndarray | None = None, categorical=()) -> dict:
    """``n_terms`` is the number of model-matrix columns (a k-level qualitative main effect
    counts k - 1, see ``doe.terms``)."""
    X = model_matrix(coded, terms, categorical)
    n, p = X.shape
    s = np.linalg.svd(X, compute_uv=False)
    out = {"n_runs": n, "n_terms": p}
    if n < p or s.min() <= 1e-12 * s.max():
        out.update(log_det=float("-inf"), d_efficiency=0.0, g_efficiency=0.0,
                   condition_number=float("inf"), avg_pred_variance=float("inf"), singular=True)
        return out
    ld = float(2.0 * np.sum(np.log(s)))
    minv = inverse_information(X)
    R = model_matrix(region if region is not None else region_points(coded, 3, categorical), terms, categorical)
    d = np.einsum("ij,jk,ik->i", R, minv, R)
    out.update(
        log_det=ld,
        d_efficiency=float(100.0 * np.exp(ld / p) / n),
        g_efficiency=float(100.0 * p / (n * d.max())),
        condition_number=float(s.max() / s.min()),
        avg_pred_variance=float(d.mean()),
        singular=not information_ok(X),
    )
    return out
