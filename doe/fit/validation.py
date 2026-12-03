"""Cross-validation, ANOVA and the summary-of-fit statistics (R2, Q2, validity, reproducibility).

* Q2 = 1 - PRESS / SS_totc.
  - ``loo``: leave one row out (replicates are left out one at a time).
  - ``kfold``: 7 groups by default; distinct design points are numbered in
    order of first appearance and point i goes to group ``i mod G`` (the
    "every G-th" assignment); all replicates of a point share its group. The
    grouping is our choice.
* ANOVA: SS_reg, SS_res, SS_totc; lack of fit and pure error from replicated
  design points; F and p from scipy.special (fdtrc), avoiding the slow scipy.stats import.
* Model validity = max(-0.2, 1 + 0.57647 log10(p_LOF))  (our scale: 1 when the
  lack-of-fit p-value is 1, 0.25 at p_LOF = 0.05).
* Reproducibility = max(-0.2, 1 - MS_pe / MS_totc), guard MS_totc >= 1e-19
  (MS_totc = SS_totc / (n - 1); our choice). Missing -> NaN.
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np
from scipy import special

DEFAULT_GROUPS = 7


def point_ids(coded: np.ndarray, decimals: int = 9) -> np.ndarray:
    """Integer id per distinct design point, numbered by first appearance."""
    keys = [tuple(np.round(r, decimals)) for r in np.atleast_2d(coded)]
    seen: dict = {}
    return np.array([seen.setdefault(k, len(seen)) for k in keys])


def cv_groups(coded: np.ndarray, method: str = "kfold", n_groups: int = DEFAULT_GROUPS) -> np.ndarray:
    n = np.atleast_2d(coded).shape[0]
    if method == "loo":
        return np.arange(n)
    if method != "kfold":
        raise ValueError(f"unknown cross-validation method {method!r}; use loo or kfold")
    ids = point_ids(coded)
    g = max(2, min(int(n_groups), ids.max() + 1))
    return ids % g


def press(fit_predict: Callable, X: np.ndarray, y: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """PRESS per Y column; ``fit_predict(Xtrain, ytrain, Xtest) -> yhat``."""
    Y = y.reshape(len(y), -1)
    out = np.zeros(Y.shape[1])
    for g in np.unique(groups):
        test = groups == g
        pred = np.asarray(fit_predict(X[~test], Y[~test], X[test])).reshape(test.sum(), -1)
        out += np.sum((Y[test] - pred) ** 2, axis=0)
    return out


def q2_from_press(press_value: float, ss_totc: float) -> float:
    return float(1.0 - press_value / ss_totc) if ss_totc > 0 else float("nan")


def model_validity(p_lof: float) -> float:
    if p_lof is None or not np.isfinite(p_lof) or p_lof <= 0:
        return float("nan")
    return max(-0.2, 1.0 + 0.57647 * math.log10(p_lof))


def reproducibility(ms_pe: float, ms_totc: float) -> float:
    if ms_pe is None or not np.isfinite(ms_pe) or not ms_totc >= 1e-19:
        return float("nan")
    return max(-0.2, 1.0 - ms_pe / ms_totc)


def _f_test(ms_num, ms_den, df_num, df_den):
    if df_num <= 0 or df_den <= 0 or not ms_den > 0:
        return float("nan"), float("nan")
    F = ms_num / ms_den
    return float(F), float(special.fdtrc(df_num, df_den, F))


def anova(y: np.ndarray, fitted: np.ndarray, n_params: int, coded: np.ndarray) -> dict:
    """ANOVA table for one response. ``n_params`` counts the constant."""
    y = np.asarray(y, dtype=float)
    n = len(y)
    resid = y - fitted
    ss_totc = float(np.sum((y - y.mean()) ** 2))
    ss_res = float(resid @ resid)
    ss_reg = ss_totc - ss_res
    df_totc, df_reg = n - 1, n_params - 1
    df_res = n - n_params
    ms = lambda ss, df: ss / df if df > 0 else float("nan")
    ms_reg, ms_res = ms(ss_reg, df_reg), ms(ss_res, df_res)
    F_reg, p_reg = _f_test(ms_reg, ms_res, df_reg, df_res)

    ids = point_ids(coded)
    ss_pe = 0.0
    for i in np.unique(ids):
        yi = y[ids == i]
        ss_pe += float(np.sum((yi - yi.mean()) ** 2))
    df_pe = n - (ids.max() + 1)
    df_lof = df_res - df_pe
    ss_lof = ss_res - ss_pe
    ms_pe, ms_lof = ms(ss_pe, df_pe), ms(ss_lof, df_lof)
    F_lof, p_lof = _f_test(ms_lof, ms_pe, df_lof, df_pe)
    ms_totc = ms(ss_totc, df_totc)
    return {
        "total_corrected": {"df": df_totc, "SS": ss_totc, "MS": ms_totc},
        "regression": {"df": df_reg, "SS": ss_reg, "MS": ms_reg, "F": F_reg, "p": p_reg},
        "residual": {"df": df_res, "SS": ss_res, "MS": ms_res},
        "lack_of_fit": {"df": df_lof, "SS": ss_lof if df_pe > 0 else float("nan"),
                        "MS": ms_lof if df_pe > 0 else float("nan"), "F": F_lof, "p": p_lof},
        "pure_error": {"df": df_pe, "SS": ss_pe if df_pe > 0 else float("nan"),
                       "MS": ms_pe if df_pe > 0 else float("nan")},
        "model_validity": model_validity(p_lof),
        "reproducibility": reproducibility(ms_pe if df_pe > 0 else float("nan"), ms_totc),
    }
