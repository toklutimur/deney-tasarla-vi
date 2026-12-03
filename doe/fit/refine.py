"""Backward elimination by Q2 that respects model hierarchy.

Each round tries removing every term that hierarchy allows (no remaining term
contains it, never the constant), refits, and keeps the removal with the best
Q2 provided Q2 does not fall below the current Q2 minus ``tolerance``.
Rounds stop when no removal qualifies or only 2 terms (constant included)
would remain (our choice).

Our choices: greedy best-Q2 order (rather than a p-value cut-off) and a
threshold equal to the current Q2 (tolerance 0 by default).

A term with a qualitative factor of k > 2 levels is removed as a whole (all its
k - 1 contrast columns together): a model is a list of terms, not columns.

Speed (MLR only; the result is the same model and history as refitting every trial): a
trial's PRESS is first *screened* with the closed form of least-squares cross-validation,
``e_G = (I - H_GG)^-1 r_G`` (leave-one-out: ``e_i = r_i / (1 - h_ii)``; Cook & Weisberg 1982),
from one SVD of the trial model instead of one refit per left-out group. Only the trials whose
screened PRESS lies within ``SCREEN_REL`` (relative) plus ``SCREEN_ABS * sum(y^2)`` of the
smallest one are then refitted exactly with ``fit_response``, in the original order and with
the original acceptance rule, and the winner is that exact fit. Q2 = 1 - PRESS / SS_totc with
the same SS_totc for every trial of a response, so the best Q2 is the smallest PRESS: as long
as the screen is closer than half the margin to the exact PRESS, every trial left out is
strictly worse than one that is refitted, and the selection (ties and threshold included) is
the one the plain loop makes. The screen is skipped (the trial is refitted exactly) when the
trial is rank-deficient, when a left-out group carries almost all of the leverage
(``min eig(I - H_GG) <= SCREEN_MIN_SLACK``) or when the effective condition number
``cond(X) / sqrt(min eig)`` exceeds ``SCREEN_MAX_COND``; there the refit's own truncation
(``fit_mlr`` rcond) could differ from the closed form. PLS always refits every trial.
"""

from __future__ import annotations

import numpy as np

from doe import progress
from doe.fit.model import ResponseModel, fit_response
from doe.fit.regression import FitError
from doe.fit.validation import cv_groups
from doe.terms import model_matrix, removable_terms, term_name

SCREEN_REL = 1e-6          # relative PRESS margin of the screen (our choice)
SCREEN_ABS = 1e-9          # absolute margin, times sum(y^2) (near-perfect fits, our choice)
SCREEN_MIN_SLACK = 1e-8    # smallest eigenvalue of I - H_GG the screen accepts
SCREEN_MAX_COND = 1e4      # largest cond(X) / sqrt(min eig) the screen accepts


def screened_press(coded: np.ndarray, y: np.ndarray, terms, groups: np.ndarray, categorical=()) -> float | None:
    """Closed-form MLR PRESS of ``terms`` on complete rows (``coded``, finite ``y``) for the
    cross-validation ``groups``; None when the screen is not safe (module docstring)."""
    X = model_matrix(coded, terms, categorical)
    n, p = X.shape
    if n < 2 or p == 0 or n <= p:
        return None
    u, s, vt = np.linalg.svd(X, full_matrices=False)
    if not s.min() > 1e-12 * s.max():
        return None
    cond = float(s.max() / s.min())
    resid = y - X @ (vt.T @ ((u.T @ y) / s))
    total = 0.0
    for g in np.unique(groups):
        idx = np.flatnonzero(groups == g)
        ug = u[idx]
        if idx.size == 1:
            slack = 1.0 - float(ug[0] @ ug[0])
            if not slack > SCREEN_MIN_SLACK or cond / np.sqrt(slack) > SCREEN_MAX_COND:
                return None
            e = resid[idx] / slack
        else:
            M = np.eye(idx.size) - ug @ ug.T
            lam = float(np.linalg.eigvalsh(M).min())
            if not lam > SCREEN_MIN_SLACK or cond / np.sqrt(lam) > SCREEN_MAX_COND:
                return None
            e = np.linalg.solve(M, resid[idx])
        total += float(e @ e)
    return total if np.isfinite(total) else None


def _shortlist(coded, y, terms, candidates, groups, categorical) -> list:
    """Candidates worth refitting exactly (module docstring), in their original order."""
    screened = [screened_press(coded, y, [x for x in terms if x != t], groups, categorical) for t in candidates]
    known = [v for v in screened if v is not None]
    if not known:
        return list(candidates)
    cut = min(known) * (1.0 + SCREEN_REL) + SCREEN_ABS * float(y @ y)
    return [t for t, v in zip(candidates, screened) if v is None or v <= cut]


def backward_eliminate(coded, y, terms, factor_names, response="y", method="mlr", cv="loo",
                       cv_groups_n=7, tolerance=0.0, n_components=None,
                       categorical=()) -> tuple[ResponseModel, list]:
    terms = list(terms)
    model = fit_response(coded, y, terms, factor_names, response, method, n_components, cv, cv_groups_n,
                         categorical)
    history = [{"removed": None, "Q2": model.summary["Q2"], "n_terms": len(terms)}]
    screen = None
    if method == "mlr" and model.anova["total_corrected"]["SS"] > 0:
        c = np.atleast_2d(np.asarray(coded, dtype=float))
        yy = np.asarray(y, dtype=float)
        ok = np.isfinite(yy)
        screen = (c[ok], yy[ok], cv_groups(c[ok], cv, cv_groups_n))
    while len(terms) > 2:
        q2_now = model.summary["Q2"]
        best = None
        candidates = removable_terms(terms)
        if screen is not None:
            candidates = _shortlist(screen[0], screen[1], terms, candidates, screen[2], categorical)
        for t in candidates:
            progress.tick()
            trial_terms = [x for x in terms if x != t]
            try:
                trial = fit_response(coded, y, trial_terms, factor_names, response, method,
                                     None if method == "pls" else n_components, cv, cv_groups_n,
                                     categorical)
            except (FitError, np.linalg.LinAlgError):
                continue
            q2 = trial.summary["Q2"]
            if not np.isfinite(q2) or q2 < q2_now - tolerance:
                continue
            if best is None or q2 > best[0]:
                best = (q2, t, trial)
        if best is None:
            break
        q2, t, model = best
        terms = [x for x in terms if x != t]
        history.append({"removed": term_name(t, factor_names), "Q2": q2, "n_terms": len(terms)})
    return model, history
