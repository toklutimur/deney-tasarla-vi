"""Multi-start desirability optimiser over coded factors.

Starts: every distinct design run (clipped into the bounds) plus the centre of
the search box, (lower + upper) / 2 (our choice). Each start runs the NR Nelder-Mead on ``-total_desirability``;
the best result is returned and every start is reported. Default bounds are the
coded box [-1, 1] per factor (the investigated range, our choice). Factors
listed in ``fixed`` are held at the given coded value.

Categorical factors (``categorical``: an index list for 2-level factors, or
``{index: levels or k}``, e.g. ``FactorSet.qual``) never take continuous values:
the continuous factors are optimised separately for every level combination of
the non-fixed categorical factors (enumeration of the discrete levels x
Nelder-Mead on the continuous part), and the best combination wins (our choice;
exhaustive, at most ``MAX_COMBINATIONS`` combinations, beyond which a clear
error asks to fix some categorical factors).

Linear constraints (``constraints``: coded ``(a, b)`` pairs, ``a . x <= b``, from
``doe.constraints.to_coded``): our choice
is a feasible retraction plus a penalty. With the fixed factors substituted, an interior
point ``c`` of {bounds, constraints} is found (``doe.constraints.interior_point``); every
trial point ``z`` is mapped to ``R(z)``, the point where the ray from ``c`` to ``z`` leaves
the feasible region (``z`` itself when feasible), and Nelder-Mead minimises
``-D(R(z)) + PENALTY * |z - R(z)|^2``. Its minimum is exactly the constrained optimum (the
penalty vanishes only on the feasible set, and ``R(z)`` is feasible), so a boundary optimum
is found without the simplex sticking to an infeasible point. Starts are retracted too, and
every reported point (best and per start) is ``R`` of the simplex result: feasible by
construction. No feasible point at all is a GoalError. Without constraints none of this
runs and results are unchanged.
"""

from __future__ import annotations

from itertools import product

import numpy as np

from doe import progress
from doe.constraints import interior_point, matrices, retraction
from doe.optimize.desirability import Goal, GoalError, total_desirability
from doe.optimize.neldermead import nelder_mead

MAX_COMBINATIONS = 1000   # level combinations of the free categorical factors (our choice)
PENALTY = 1e4             # weight of |z - R(z)|^2 outside the constraints (our choice, as neldermead)


def _codes(categorical, j) -> np.ndarray:
    if isinstance(categorical, dict):
        v = categorical[j]
        k = int(v) if isinstance(v, (int, np.integer)) else len(v)
    else:
        k = 2
    return np.linspace(-1.0, 1.0, k)


def _predict_all(models: dict, x: np.ndarray) -> dict:
    return {name: float(m.predict(x[None, :])[0]) for name, m in models.items()}


def optimize(models: dict, goals: list[Goal], n_factors: int, starts=None, lower=None, upper=None,
             fixed: dict | None = None, scheme: str = "distance", bounds: str = "clip",
             ftol: float = 1e-10, max_evals: int = 5000, start_range: float = 0.2,
             categorical=(), constraints=None) -> dict:
    """``models``: response name -> object with ``predict(coded_2d)``."""
    missing = [g.response for g in goals if g.response not in models]
    if missing:
        raise GoalError(f"no model for responses {missing}")
    if not goals:
        raise GoalError("at least one goal is required")
    lo = np.full(n_factors, -1.0) if lower is None else np.asarray(lower, dtype=float)
    hi = np.full(n_factors, 1.0) if upper is None else np.asarray(upper, dtype=float)
    if np.any(lo > hi):
        raise GoalError("lower bound above upper bound")
    fixed = dict(fixed or {})
    for j in categorical:
        if j in fixed and not np.any(np.isclose(fixed[j], _codes(categorical, j))):
            raise GoalError(f"categorical factor {j} can only be fixed at one of its levels "
                            f"(coded {_codes(categorical, j).tolist()})")
    cat_free = [j for j in categorical if j not in fixed]
    n_combo = int(np.prod([len(_codes(categorical, j)) for j in cat_free]))
    if n_combo > MAX_COMBINATIONS:
        raise GoalError(f"{n_combo} level combinations of the categorical factors is more than "
                        f"{MAX_COMBINATIONS}; fix some categorical factors at a level")
    free = [j for j in range(n_factors) if j not in fixed and j not in set(categorical)]
    # the search needs only the responses that carry a goal (total_desirability reads no other);
    # every response is still predicted at the reported optimum
    goal_models = {g.response: models[g.response] for g in goals}

    centre = 0.5 * (lo + hi)
    pts = [centre] + ([] if starts is None else list(np.atleast_2d(np.asarray(starts, dtype=float))))

    A_all, b_all = matrices(constraints, n_factors)
    runs = []
    for n_combo_done, combo in enumerate(product(*(_codes(categorical, j).tolist() for j in cat_free))):
        held = dict(fixed)
        held.update(zip(cat_free, combo))

        def full_x(z, held=held):
            x = np.empty(n_factors)
            x[free] = z
            for j, v in held.items():
                x[j] = v
            return x

        def raw(z, full_x=full_x):
            return -total_desirability(goals, _predict_all(goal_models, full_x(z)), scheme)[0]

        retract = None
        if constraints:
            x_held = full_x(np.zeros(len(free)))
            x_held[free] = 0.0
            A, b = A_all[:, free], b_all - A_all @ x_held
            c = interior_point(A, b, lo[free], hi[free])
            if c is None:
                continue  # this level combination has no feasible setting
            retract = retraction(c, A, b, lo[free], hi[free])

        if retract is None:
            objective = raw
        else:
            def objective(z, raw=raw, retract=retract):
                zr = retract(z)
                return raw(zr) + PENALTY * float(np.sum((z - zr) ** 2))

        if not free:
            x = full_x(np.empty(0))
            runs.append({"start": x.tolist(), "x": x.tolist(), "desirability": -raw(np.empty(0)),
                         "n_evals": 1, "converged": True})
            continue
        seen, start_points = set(), []
        for s in pts:
            z = np.clip(np.asarray(s, dtype=float), lo, hi)[free]
            if retract is not None:
                z = retract(z)
            key = tuple(np.round(z, 9))
            if key not in seen:
                seen.add(key)
                start_points.append(z)
        for n_done, z0 in enumerate(start_points):
            progress.step(n_combo_done + n_done / len(start_points), n_combo)
            r = nelder_mead(objective, z0, lo[free], hi[free], ftol=ftol, max_evals=max_evals,
                            start_range=start_range, bounds=bounds)
            zx = r.x if retract is None else retract(r.x)
            runs.append({"start": full_x(z0).tolist(), "x": full_x(zx).tolist(),
                         "desirability": -r.fun if retract is None else -raw(zx),
                         "n_evals": r.n_evals, "converged": r.converged})
    if not runs:
        raise GoalError("the constraints leave no feasible factor setting inside the optimisation bounds")
    best = max(runs, key=lambda d: d["desirability"])
    xb = np.asarray(best["x"])
    y = _predict_all(models, xb)
    total, per = total_desirability(goals, y, scheme)
    return {"x_coded": xb.tolist(), "predicted": y, "desirability": total, "per_response": per,
            "scheme": scheme, "starts": runs}
