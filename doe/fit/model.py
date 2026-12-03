"""Fitted response models: MLR or PLS on coded factors, with summary statistics.

``fit_response`` fits one response. Each response is fitted on its own (our
choice; a joint PLS over all Y, which ``select_components`` and ``fit_pls``
support for matrices, is not used by the model API).

Statistics (standard definitions): R2 = 1 - SS_res/SS_totc,
R2adj = 1 - (SS_res/df_res)/(SS_totc/df_totc), Q2 = 1 - PRESS/SS_totc. Leave-one-out MLR only:
PRESS and Q2 are undefined (NaN) when a left-out row has leverage 1 (``_loo_mlr_predict``, our choice).
Coefficient CIs: b +- t(0.975, df_res) * sqrt(MS_res * diag((X'X)^-1)); for PLS
the same MLR-type covariance is used as an approximation (our choice). Rows whose
response is NaN
are dropped before fitting (our choice for missing values).

Qualitative factors with k > 2 levels (``categorical`` = ``{index: levels}``, e.g.
``FactorSet.qual``) are expanded into k - 1 sum-to-zero contrast columns
(``doe.terms``): there is one coefficient row per model-matrix column, labelled
``Factor[level]`` for each non-reference level, so a qualitative main effect
takes k - 1 regression degrees of freedom. ``level_effects`` adds, per
qualitative main effect, the effect of every level including the reference
(first) level, which is minus the sum of the others (sum-to-zero identity);
``reference_coefficients`` gives that reference effect a full coefficient row with SE, CI
and p (``reference_rows``).

Component selection for PLS (cross-validation, Wold 1978): component a is added while
a <= min(K, N-3) (at least 1), its Y-variance explained is >= 1 %, and
Q2_a = 1 - PRESS_a / SS_(a-1) exceeds the limit 0.097 for the total and, for
M responses, for at least round(sqrt(M)) (M < 25) or round(0.2 M) of them.
The 0.097 limit is our choice (the usual large-sample rule for PLS components).
The "no later component > 3 %" look-ahead is not
implemented: selection stops at the first insignificant component.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import special

from doe.fit.regression import FitError, fit_mlr, fit_pls, vip
from doe.fit.validation import DEFAULT_GROUPS, anova, cv_groups, press, q2_from_press
from doe.terms import column_names, column_terms, model_matrix, n_columns, qual_levels, term_name

Q2_LIMIT = 0.097
MIN_EXPLAINED = 0.01


def _needed(m: int) -> int:
    need = np.sqrt(m) if m < 25 else 0.2 * m
    return int(need + 0.5)


def select_components(X: np.ndarray, Y: np.ndarray, groups: np.ndarray, q2_limit: float = Q2_LIMIT) -> dict:
    """Choose the number of PLS components by cross-validated Q2."""
    Y = np.atleast_2d(np.asarray(Y, dtype=float).T).T
    N, K = X.shape[0], X.shape[1] - 1
    M = Y.shape[1]
    a_max = max(1, min(K, N - 3))
    ss_prev = np.sum((Y - Y.mean(axis=0)) ** 2, axis=0)
    ss0 = ss_prev.copy()
    history = []
    chosen = 1
    for a in range(1, a_max + 1):
        try:
            full = fit_pls(X, Y, a)
            if full.n_components < a:
                break  # X space exhausted: nothing left to add
            pr = press(lambda Xt, Yt, Xv: Xv @ fit_pls(Xt, Yt, a).coef, X, Y, groups)
        except (FitError, np.linalg.LinAlgError):
            break
        resid = Y - X @ full.coef
        ss_a = np.sum(resid**2, axis=0)
        explained = float((ss_prev.sum() - ss_a.sum()) / ss0.sum())
        q2_comp = 1.0 - pr / ss_prev
        q2_tot = float(1.0 - pr.sum() / ss_prev.sum())
        q2_cum = float(1.0 - pr.sum() / ss0.sum())
        ok = (explained >= MIN_EXPLAINED and q2_tot > q2_limit
              and (M == 1 or int(np.sum(q2_comp > q2_limit)) >= _needed(M)))
        history.append({"component": a, "q2": q2_tot, "q2_cum": q2_cum, "explained": explained,
                        "significant": bool(ok)})
        if not ok:
            break
        chosen = a
        ss_prev = ss_a
    return {"n_components": chosen, "history": history}


@dataclass
class ResponseModel:
    response: str
    factor_names: list
    terms: list
    method: str
    coef: np.ndarray
    n_components: int | None = None
    summary: dict = field(default_factory=dict)
    anova: dict = field(default_factory=dict)
    coefficients: list = field(default_factory=list)
    leverage: list = field(default_factory=list)
    residuals: list = field(default_factory=list)
    component_history: list = field(default_factory=list)
    vip: dict | None = None
    categorical: dict = field(default_factory=dict)   # {factor index: levels} (k > 2 matters)
    reference_coefficients: list = field(default_factory=list)   # see ``reference_rows``

    @property
    def term_names(self) -> list[str]:
        return [term_name(t, self.factor_names) for t in self.terms]

    @property
    def column_names(self) -> list[str]:
        """One label per coefficient (model-matrix column)."""
        return column_names(self.terms, self.factor_names, self.categorical)

    @property
    def df_residual(self) -> int:
        return int(self.summary.get("df_residual", 0))

    @property
    def s_residual(self) -> float:
        return float(self.summary.get("s_residual", float("nan")))

    def predict(self, coded: np.ndarray) -> np.ndarray:
        return model_matrix(np.atleast_2d(coded), self.terms, self.categorical) @ self.coef

    def to_dict(self) -> dict:
        d = self._base_dict()
        multi = qual_levels(self.categorical)
        if multi:
            # only with a qualitative factor of more than 2 levels: 2-level and quantitative
            # models keep exactly the 1.4 keys
            d["qualitative"] = {str(j): [_py(v) for v in self.categorical[j]] for j in sorted(multi)}
            d["column_names"] = self.column_names
            d["level_effects"] = level_effects(self)
            d["reference_coefficients"] = self.reference_coefficients
        return d

    def _base_dict(self) -> dict:
        return {
            "response": self.response,
            "method": self.method,
            "n_components": self.n_components,
            "terms": [list(t) for t in self.terms],
            "term_names": self.term_names,
            "coef": self.coef.tolist(),
            "summary": self.summary,
            "anova": self.anova,
            "coefficients": self.coefficients,
            "leverage": self.leverage,
            "residuals": self.residuals,
            "component_history": self.component_history,
            "vip": self.vip,
        }

    @classmethod
    def from_dict(cls, d: dict, factor_names: list, categorical=None) -> "ResponseModel":
        """``categorical`` (``FactorSet.qual``) defaults to the stored ``qualitative`` key. A model
        file is checked for shape first (a FitError names the bad key): terms are lists of factor
        indices, ``coef`` has one number per model-matrix column, ``summary`` is an object."""
        _check_model_dict(d, len(factor_names))
        if categorical is None:
            categorical = {int(j): tuple(v) for j, v in (d.get("qualitative") or {}).items()}
        terms = [tuple(t) for t in d["terms"]]
        width = n_columns(terms, categorical if isinstance(categorical, dict) else ())
        if len(d["coef"]) != width:
            raise FitError(f"model {d['response']!r}: {len(d['coef'])} coefficients for {width} model columns")
        return cls(response=d["response"], factor_names=list(factor_names),
                   terms=[tuple(t) for t in d["terms"]], method=d["method"],
                   coef=np.asarray(d["coef"], dtype=float), n_components=d.get("n_components"),
                   summary=d.get("summary", {}), anova=d.get("anova", {}),
                   coefficients=d.get("coefficients", []),
                   categorical=dict(categorical) if isinstance(categorical, dict) else {},
                   reference_coefficients=d.get("reference_coefficients", []))


def _py(v):
    return v.item() if isinstance(v, np.generic) else v


def _check_model_dict(d, n_factors: int) -> None:
    """Shape of one response model read from a file (``ResponseModel.from_dict``)."""
    if not isinstance(d, dict):
        raise FitError(f"a response model must be an object, got {type(d).__name__}")
    for key in ("response", "terms", "method", "coef"):
        if key not in d:
            raise FitError(f"response model: missing key {key!r}")
    name = d["response"]
    if not isinstance(name, str) or not isinstance(d["method"], str):
        raise FitError("response model: 'response' and 'method' must be texts")
    terms = d["terms"]
    if not isinstance(terms, list) or not all(isinstance(t, list) for t in terms):
        raise FitError(f"model {name!r}: 'terms' must be a list of factor-index lists")
    for t in terms:
        if not all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < n_factors for i in t):
            raise FitError(f"model {name!r}: term {t!r} is not a list of factor indices 0..{n_factors - 1}"[:200])
    coef = d["coef"]
    if not isinstance(coef, list) or not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in coef):
        raise FitError(f"model {name!r}: 'coef' must be a list of numbers")
    for key in ("summary", "anova"):
        if key in d and not isinstance(d[key], dict):
            raise FitError(f"model {name!r}: {key!r} must be an object")
    for key in ("coefficients", "reference_coefficients"):
        if key in d and not isinstance(d[key], list):
            raise FitError(f"model {name!r}: {key!r} must be a list")
    q = d.get("qualitative")
    if q is not None and (not isinstance(q, dict) or not all(isinstance(v, list) for v in q.values())):
        raise FitError(f"model {name!r}: 'qualitative' must be an object {{factor index: levels}}")


def level_effects(model: ResponseModel) -> dict:
    """Per qualitative main effect with k > 2 levels: ``{factor: {level: effect}}``, every level
    including the reference (first) level, whose effect is minus the sum of the k - 1
    coefficients (sum-to-zero coding, ``doe.terms``)."""
    ql = qual_levels(model.categorical)
    col_term = column_terms(model.terms, model.categorical)
    out = {}
    for j, k in ql.items():
        if (j,) not in model.terms:
            continue
        ti = model.terms.index((j,))
        cols = [c for c, t in enumerate(col_term) if t == ti]
        b = [float(model.coef[c]) for c in cols]
        levels = [str(v) for v in model.categorical[j]]
        eff = {levels[0]: -float(np.sum(b))}
        eff.update({levels[c]: b[c - 1] for c in range(1, k)})
        out[model.factor_names[j]] = eff
    return out


def reference_rows(terms, factor_names, categorical, coef, xtx_inv, s_res: float, df_res: int) -> list[dict]:
    """Coefficient rows of the reference (first) levels: one per qualitative main effect with
    k > 2 levels, in the format of ``ResponseModel.coefficients`` plus ``factor``, ``level`` and
    ``after`` (the model-matrix column the row follows: the factor's last level column).

    With sum-to-zero coding the reference effect is ``w'b`` with ``w = -1`` on the factor's
    k - 1 columns (minus their sum, the value ``level_effects`` gives), so its variance is
    ``s^2 w'(X'X)^-1 w``: the sum of the k - 1 x k - 1 block of ``(X'X)^-1`` times ``s^2``. The
    CI and p use the t quantile with the residual DF, as every other row; for PLS the same
    MLR-type covariance approximation (module docstring). A 2-level factor gets no row: its
    reference effect is exactly minus its single coefficient (our choice, keeps the k = 2
    output identical to a -1/+1 factor). Interactions with a qualitative factor get no
    reference rows (our choice; not part of the fit output)."""
    ql = qual_levels(categorical)
    col_term = column_terms(terms, categorical)
    tq = special.stdtrit(df_res, 0.975) if df_res > 0 else float("nan")
    out = []
    for j, k in ql.items():
        if (j,) not in terms:
            continue
        ti = terms.index((j,))
        cols = [c for c, t in enumerate(col_term) if t == ti]
        b = -float(np.sum([float(coef[c]) for c in cols]))
        var = float(np.sum(xtx_inv[np.ix_(cols, cols)]))
        se = float(np.sqrt(max(var, 0.0)) * s_res)
        tval = b / se if se > 0 else float("nan")
        level = str(categorical[j][0])
        out.append({
            "term": f"{factor_names[j]}[{level}]", "coef": b, "se": se,
            "ci_low": float(b - tq * se), "ci_high": float(b + tq * se),
            "p": float(2 * special.stdtr(df_res, -abs(tval))) if np.isfinite(tval) else float("nan"),
            "factor": factor_names[j], "level": level, "after": int(cols[-1]),
        })
    return sorted(out, key=lambda r: r["after"])


def _loo_mlr_predict(Xt: np.ndarray, yt: np.ndarray, Xv: np.ndarray) -> np.ndarray:
    """Leave-one-out MLR prediction of the left-out row ``Xv``; NaN when the other rows cannot
    estimate it, i.e. the row has leverage 1 (not in the row space of the others). There the
    closed-form PRESS residual e/(1 - h) is 0/0 and the refit's minimum-norm prediction depends
    on the factor coding, so PRESS and Q2 are reported undefined (our choice). K-fold cross-validation keeps the minimum-norm refit unchanged (``_fitter``)."""
    res = fit_mlr(Xt, yt)
    pred = Xv @ res.coef
    bad = ~res.estimable(Xv)
    if bad.any():
        pred = np.array(pred, dtype=float)
        pred[bad] = np.nan
    return pred


def _fitter(method: str, n_components: int | None, cv: str = "kfold"):
    if method == "mlr":
        if cv == "loo":
            return _loo_mlr_predict
        return lambda Xt, yt, Xv: Xv @ fit_mlr(Xt, yt).coef
    return lambda Xt, yt, Xv: Xv @ fit_pls(Xt, yt, n_components).coef


def fit_response(coded: np.ndarray, y, terms, factor_names, response: str = "y", method: str = "mlr",
                 n_components: int | None = None, cv: str = "loo", cv_groups_n: int = DEFAULT_GROUPS,
                 categorical=()) -> ResponseModel:
    """``categorical``: ``FactorSet.qual`` (needed for qualitative factors of more than 2
    levels; an index list or nothing gives the 2-level / quantitative model)."""
    coded = np.atleast_2d(np.asarray(coded, dtype=float))
    y = np.asarray(y, dtype=float)
    ok = np.isfinite(y)
    coded, y = coded[ok], y[ok]
    X = model_matrix(coded, terms, categorical)
    labels = column_names(terms, factor_names, categorical)
    n, p = X.shape
    if n < 2:
        raise FitError(f"response {response}: fewer than 2 observations")
    mlr = fit_mlr(X, y)
    groups = cv_groups(coded, cv, cv_groups_n)
    history: list = []
    vip_values = None
    if method == "mlr":
        coef = mlr.coef
    elif method == "pls":
        if p < 2 or terms[0] != ():
            raise FitError("PLS needs a constant term (no '-1') and at least one other term")
        if n_components is None:
            sel = select_components(X, y, groups)
            n_components, history = sel["n_components"], sel["history"]
        res = fit_pls(X, y, n_components)
        n_components = res.n_components
        coef = res.coef[:, 0]
        vip_values = dict(zip(labels[1:], vip(res).tolist()))
    else:
        raise FitError(f"unknown fit method {method!r}; use mlr or pls")

    fitted = X @ coef
    resid = y - fitted
    n_params = mlr.rank
    tab = anova(y, fitted, n_params, coded)
    ss_totc = tab["total_corrected"]["SS"]
    ss_res = tab["residual"]["SS"]
    df_res = n - n_params
    pr = float(press(_fitter(method, n_components, cv), X, y, groups)[0])
    r2 = 1.0 - ss_res / ss_totc if ss_totc > 0 else float("nan")
    r2adj = (1.0 - (ss_res / df_res) / (ss_totc / (n - 1))) if df_res > 0 and ss_totc > 0 else float("nan")
    s_res = float(np.sqrt(ss_res / df_res)) if df_res > 0 else float("nan")

    coefs = []
    tq = special.stdtrit(df_res, 0.975) if df_res > 0 else float("nan")
    se = np.sqrt(np.clip(np.diag(mlr.xtx_inv), 0, None)) * s_res
    for i, label in enumerate(labels):
        tval = coef[i] / se[i] if se[i] > 0 else float("nan")
        coefs.append({
            "term": label, "coef": float(coef[i]), "se": float(se[i]),
            "ci_low": float(coef[i] - tq * se[i]), "ci_high": float(coef[i] + tq * se[i]),
            "p": float(2 * special.stdtr(df_res, -abs(tval))) if np.isfinite(tval) else float("nan"),
        })
    summary = {
        "n": int(n), "n_missing": int((~ok).sum()), "n_terms": int(p), "rank": int(mlr.rank),
        "R2": float(r2), "R2adj": float(r2adj), "Q2": q2_from_press(pr, ss_totc), "PRESS": pr,
        "cv": cv, "cv_groups": int(len(np.unique(groups))),
        "model_validity": tab["model_validity"], "reproducibility": tab["reproducibility"],
        "condition_number": mlr.condition_number, "df_residual": int(df_res), "s_residual": s_res,
    }
    cat = dict(categorical) if isinstance(categorical, dict) else {}
    refs = reference_rows(list(terms), list(factor_names), cat, coef, mlr.xtx_inv, s_res, df_res)
    return ResponseModel(response, list(factor_names), list(terms), method, np.asarray(coef, float),
                         n_components if method == "pls" else None, summary, tab, coefs,
                         mlr.leverage.tolist(), resid.tolist(), history, vip_values, cat, refs)
